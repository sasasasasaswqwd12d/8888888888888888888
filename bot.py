import os
import sqlite3
import discord
from discord import app_commands
from discord.ext import commands
from datetime import datetime
import asyncio

# === Настройки ===
TOKEN = os.getenv("DISCORD_TOKEN")
APPLICATION_CHANNEL_ID_PLACEHOLDER = None  # будет передаваться через команду
MOD_ROLES = {1458801623047340062, 1458801592215142485}
RECRUITER_ROLE_ID = 1458801623047340062
MEMBER_ROLE_IDS = [1458801407418171537, 1458802152058126437]
LOG_CHANNEL_ID = 1450181312769167500  # из ваших воспоминаний

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# === Инициализация БД ===
def init_db():
    conn = sqlite3.connect("applications.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            age TEXT,
            real_name TEXT,
            source TEXT,
            submitted_at TEXT NOT NULL,
            status TEXT DEFAULT 'pending', -- pending / accepted / rejected / called
            channel_id INTEGER NOT NULL
        )
    """)
    conn.commit()
    conn.close()

# === Логирование действий ===
async def log_action(guild: discord.Guild, message: str):
    log_channel = guild.get_channel(LOG_CHANNEL_ID)
    if log_channel:
        await log_channel.send(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}")

# === Команда /набор ===
@bot.tree.command(name="набор", description="Отправить объявление о наборе в семью WAGNER")
@app_commands.describe(channel_id="ID канала, куда отправлять заявки")
@app_commands.checks.has_role(RECRUITER_ROLE_ID)
async def recruitment(interaction: discord.Interaction, channel_id: str):
    try:
        app_channel = bot.get_channel(int(channel_id))
        if not app_channel or not isinstance(app_channel, discord.TextChannel):
            await interaction.response.send_message("❌ Указан недействительный ID канала.", ephemeral=True)
            return
    except ValueError:
        await interaction.response.send_message("❌ ID канала должен быть числом.", ephemeral=True)
        return

    embed = discord.Embed(
        title="🛡️ Семья **WAGNER** — открыт набор!",
        description=(
            "🔥 Мы ищем новых членов семьи!\n\n"
            "✅ **Критерии:**\n"
            "• Возраст от **14 лет**\n"
            "• Адекватность\n"
            "• Рабочий микрофон\n\n"
            "Присоединяйся к нам и стань частью легенды!"
        ),
        color=discord.Color.dark_red()
    )
    embed.set_thumbnail(url="https://i.imgur.com/4LqKkFh.png")  # можно заменить на свой логотип

    class ApplyButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="📄 Подать заявку", style=discord.ButtonStyle.green)

        async def callback(self, button_interaction: discord.Interaction):
            modal = ApplicationModal(app_channel.id)
            await button_interaction.response.send_modal(modal)

    view = discord.ui.View(timeout=None)
    view.add_item(ApplyButton())

    await interaction.channel.send(embed=embed, view=view)
    await interaction.response.send_message("✅ Объявление о наборе отправлено!", ephemeral=True)

# === Модальное окно заявки ===
class ApplicationModal(discord.ui.Modal, title="📝 Заявка в семью WAGNER"):
    def __init__(self, target_channel_id: int):
        super().__init__()
        self.target_channel_id = target_channel_id

        self.nickname = discord.ui.TextInput(
            label="Ваш ник на сервере",
            placeholder="Например: John_Doe",
            required=True,
            max_length=32
        )
        self.age = discord.ui.TextInput(
            label="Ваш возраст",
            placeholder="14+",
            required=True,
            max_length=3
        )
        self.real_name = discord.ui.TextInput(
            label="Настоящее имя",
            placeholder="Иван",
            required=True,
            max_length=30
        )
        self.source = discord.ui.TextInput(
            label="Откуда узнали о семье?",
            placeholder="Друзья / YouTube / Discord и т.д.",
            required=True,
            max_length=100
        )

        self.add_item(self.nickname)
        self.add_item(self.age)
        self.add_item(self.real_name)
        self.add_item(self.source)

    async def on_submit(self, interaction: discord.Interaction):
        user = interaction.user
        guild = interaction.guild

        # Сохраняем в БД
        conn = sqlite3.connect("applications.db")
        cursor = conn.cursor()
        now = datetime.utcnow().isoformat()
        cursor.execute("""
            INSERT INTO applications
            (user_id, username, age, real_name, source, submitted_at, channel_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (user.id, str(user), self.age.value, self.real_name.value, self.source.value, now, self.target_channel_id))
        app_id = cursor.lastrowid
        conn.commit()
        conn.close()

        # Отправляем заявку в целевой канал
        target_channel = guild.get_channel(self.target_channel_id)
        if not target_channel:
            await interaction.response.send_message("❌ Канал для заявок не найден.", ephemeral=True)
            return

        embed = discord.Embed(
            title="📥 Новая заявка в WAGNER",
            color=discord.Color.orange(),
            timestamp=datetime.fromisoformat(now)
        )
        embed.add_field(name="Ник на сервере", value=self.nickname.value, inline=False)
        embed.add_field(name="Возраст", value=self.age.value, inline=True)
        embed.add_field(name="Настоящее имя", value=self.real_name.value, inline=True)
        embed.add_field(name="Откуда узнал", value=self.source.value, inline=False)
        embed.set_footer(text=f"ID заявки: {app_id} | Подал: {user} ({user.id})")

        view = ApplicationActionView(app_id, user.id, self.target_channel_id)
        await target_channel.send(content=f"<@{user.id}>", embed=embed, view=view)

        await interaction.response.send_message("✅ Ваша заявка отправлена! Ожидайте решения.", ephemeral=True)
        await log_action(guild, f"Пользователь {user} ({user.id}) подал заявку в семью WAGNER.")

# === Кнопки обработки заявки ===
class ApplicationActionView(discord.ui.View):
    def __init__(self, app_id: int, applicant_id: int, channel_id: int):
        super().__init__(timeout=None)
        self.app_id = app_id
        self.applicant_id = applicant_id
        self.channel_id = channel_id

    @discord.ui.button(label="📞 Вызов на обзвон", style=discord.ButtonStyle.blurple)
    async def call_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.top_role.id not in MOD_ROLES:
            await interaction.response.send_message("❌ У вас нет прав для этого действия.", ephemeral=True)
            return

        applicant = interaction.guild.get_member(self.applicant_id)
        if applicant:
            try:
                await applicant.send("🔔 Вы были вызваны на обзвон! Пожалуйста, зайдите в любой голосовой канал.")
                await interaction.response.send_message("✅ Вызов отправлен в ЛС.", ephemeral=True)
            except discord.Forbidden:
                await interaction.response.send_message("⚠️ Не удалось отправить ЛС пользователю.", ephemeral=True)
        else:
            await interaction.response.send_message("⚠️ Пользователь не найден.", ephemeral=True)

        # Обновляем статус в БД
        conn = sqlite3.connect("applications.db")
        cursor = conn.cursor()
        cursor.execute("UPDATE applications SET status = ? WHERE id = ?", ("called", self.app_id))
        conn.commit()
        conn.close()

        await log_action(interaction.guild, f"{interaction.user} вызвал на обзвон пользователя <@{self.applicant_id}>.")

    @discord.ui.button(label="✅ Одобрено", style=discord.ButtonStyle.green)
    async def accept_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.top_role.id not in MOD_ROLES:
            await interaction.response.send_message("❌ У вас нет прав для этого действия.", ephemeral=True)
            return

        applicant = interaction.guild.get_member(self.applicant_id)
        if not applicant:
            await interaction.response.send_message("⚠️ Пользователь не найден.", ephemeral=True)
            return

        # Выдача ролей
        for role_id in MEMBER_ROLE_IDS:
            role = interaction.guild.get_role(role_id)
            if role:
                await applicant.add_roles(role)

        # Отправка ЛС
        try:
            await applicant.send(
                "🎉 Поздравляем! Вы приняты в семью **WAGNER**!\n"
                "📌 В игре обязательно смените фамилию на **WAGNER**."
            )
        except discord.Forbidden:
            pass  # Игнорируем, если ЛС закрыты

        await interaction.response.send_message("✅ Заявка одобрена. Роли выданы.", ephemeral=True)

        # Обновление БД
        conn = sqlite3.connect("applications.db")
        cursor = conn.cursor()
        cursor.execute("UPDATE applications SET status = ? WHERE id = ?", ("accepted", self.app_id))
        conn.commit()
        conn.close()

        await log_action(interaction.guild, f"{interaction.user} одобрил заявку пользователя <@{self.applicant_id}>.")

    @discord.ui.button(label="❌ Отказ", style=discord.ButtonStyle.red)
    async def reject_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.top_role.id not in MOD_ROLES:
            await interaction.response.send_message("❌ У вас нет прав для этого действия.", ephemeral=True)
            return

        # Открываем модальное окно для причины отказа
        modal = RejectionReasonModal(self.app_id, self.applicant_id, interaction.guild)
        await interaction.response.send_modal(modal)

class RejectionReasonModal(discord.ui.Modal, title="Укажите причину отказа"):
    def __init__(self, app_id: int, applicant_id: int, guild: discord.Guild):
        super().__init__()
        self.app_id = app_id
        self.applicant_id = applicant_id
        self.guild = guild

        self.reason = discord.ui.TextInput(
            label="Причина отказа",
            style=discord.TextStyle.paragraph,
            placeholder="Например: не соответствует критериям...",
            required=True,
            max_length=300
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction):
        applicant = self.guild.get_member(self.applicant_id)
        if applicant:
            try:
                await applicant.send(f"❌ Ваша заявка в семью **WAGNER** отклонена.\n**Причина:** {self.reason.value}")
            except discord.Forbidden:
                pass

        # Обновляем БД
        conn = sqlite3.connect("applications.db")
        cursor = conn.cursor()
        cursor.execute("UPDATE applications SET status = ? WHERE id = ?", ("rejected", self.app_id))
        conn.commit()
        conn.close()

        await interaction.response.send_message("✅ Отказ отправлен.", ephemeral=True)
        await log_action(self.guild, f"{interaction.user} отклонил заявку пользователя <@{self.applicant_id}>. Причина: {self.reason.value}")

# === Команда статистики /статистика ===
@bot.tree.command(name="статистика", description="Показать статистику по заявкам")
@app_commands.checks.has_any_role(*MOD_ROLES)
async def stats(interaction: discord.Interaction):
    conn = sqlite3.connect("applications.db")
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM applications")
    total = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM applications WHERE status = 'accepted'")
    accepted = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM applications WHERE status = 'rejected'")
    rejected = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM applications WHERE status = 'called'")
    called = cursor.fetchone()[0]
    conn.close()

    embed = discord.Embed(title="📊 Статистика заявок WAGNER", color=discord.Color.blue())
    embed.add_field(name="Всего заявок", value=str(total), inline=False)
    embed.add_field(name="Одобрено", value=str(accepted), inline=True)
    embed.add_field(name="Отклонено", value=str(rejected), inline=True)
    embed.add_field(name="Вызвано на обзвон", value=str(called), inline=False)

    await interaction.response.send_message(embed=embed, ephemeral=True)

# === Обработка ошибок ===
@recruitment.error
async def recruitment_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.MissingRole):
        await interaction.response.send_message("❌ У вас нет роли для использования этой команды.", ephemeral=True)

@stats.error
async def stats_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.MissingAnyRole):
        await interaction.response.send_message("❌ У вас нет доступа к этой команде.", ephemeral=True)

# === Запуск ===
@bot.event
async def on_ready():
    init_db()
    await bot.tree.sync()
    print(f"✅ Бот {bot.user} запущен и готов к работе!")

bot.run(TOKEN)
