
import os
import sqlite3
import discord
from discord.ext import commands
from discord import app_commands
from dotenv import load_dotenv

# =========================================
# NEXUS STORE BOT
# =========================================

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")

if not TOKEN:
    raise RuntimeError("Configure DISCORD_TOKEN no Railway.")

# =========================================
# BANCO DE DADOS
# =========================================

db = sqlite3.connect("nexus.db")
db.execute("PRAGMA journal_mode=WAL")

db.execute("""
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    price REAL NOT NULL,
    description TEXT
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS tickets (
    user_id INTEGER,
    channel_id INTEGER
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
)
""")

db.commit()


def get_setting(key, default=""):
    row = db.execute(
        "SELECT value FROM settings WHERE key=?",
        (key,)
    ).fetchone()

    return row[0] if row else default


def set_setting(key, value):
    db.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        (key, str(value))
    )
    db.commit()


SUPPORT_ROLE_ID = int(get_setting("support_role", "0"))
TICKET_CATEGORY_ID = int(get_setting("ticket_category", "0"))
LOG_CHANNEL_ID = int(get_setting("log_channel", "0"))


# =========================================
# BOT
# =========================================

intents = discord.Intents.default()

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)


def admin(interaction):
    return (
        interaction.guild is not None
        and interaction.user.guild_permissions.administrator
    )


async def registrar_log(guild, mensagem):

    if not LOG_CHANNEL_ID:
        return

    channel = guild.get_channel(LOG_CHANNEL_ID)

    if channel:
        try:
            await channel.send(mensagem)
        except discord.HTTPException:
            pass


# =========================================
# CONFIGURAÇÕES
# =========================================

@bot.tree.command(
    name="configurar",
    description="Configurar os canais e cargos da loja"
)
@app_commands.describe(
    cargo="Selecione o cargo de atendimento",
    categoria="Selecione a categoria dos tickets tradicionais",
    logs="Selecione o canal de logs"
)
async def configurar(
    interaction: discord.Interaction,
    cargo: discord.Role,
    categoria: discord.CategoryChannel,
    logs: discord.TextChannel
):

    if not admin(interaction):
        return await interaction.response.send_message(
            "❌ Você não tem permissão.",
            ephemeral=True
        )

    if (
        cargo >= interaction.guild.me.top_role
        and cargo != interaction.guild.default_role
    ):
        return await interaction.response.send_message(
            "❌ O cargo do bot precisa estar acima do cargo de atendimento.",
            ephemeral=True
        )

    global SUPPORT_ROLE_ID
    global TICKET_CATEGORY_ID
    global LOG_CHANNEL_ID

    SUPPORT_ROLE_ID = cargo.id
    TICKET_CATEGORY_ID = categoria.id
    LOG_CHANNEL_ID = logs.id

    set_setting("support_role", cargo.id)
    set_setting("ticket_category", categoria.id)
    set_setting("log_channel", logs.id)

    embed = discord.Embed(
        title="⚙️ NEXUS STORE",
        description="Configurações salvas com sucesso!",
        color=discord.Color.purple()
    )

    embed.add_field(
        name="👥 Atendimento",
        value=cargo.mention,
        inline=False
    )

    embed.add_field(
        name="📁 Categoria",
        value=categoria.name,
        inline=False
    )

    embed.add_field(
        name="📝 Logs",
        value=logs.mention,
        inline=False
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# =========================================
# PIX
# =========================================

@bot.tree.command(
    name="pix",
    description="Cadastrar ou atualizar o PIX da loja"
)
@app_commands.describe(
    tipo="Tipo da chave PIX",
    chave="Chave PIX",
    titular="Nome do titular",
    banco="Banco ou instituição"
)
@app_commands.choices(tipo=[
    app_commands.Choice(name="CPF", value="CPF"),
    app_commands.Choice(name="CNPJ", value="CNPJ"),
    app_commands.Choice(name="E-mail", value="E-mail"),
    app_commands.Choice(name="Telefone", value="Telefone"),
    app_commands.Choice(name="Aleatória", value="Aleatória")
])
async def pix(
    interaction: discord.Interaction,
    tipo: app_commands.Choice[str],
    chave: str,
    titular: str,
    banco: str
):

    if not admin(interaction):
        return await interaction.response.send_message(
            "❌ Apenas administradores podem configurar o PIX.",
            ephemeral=True
        )

    if (
        not chave.strip()
        or len(chave) > 200
        or len(titular) > 100
        or len(banco) > 100
    ):
        return await interaction.response.send_message(
            "❌ Verifique os dados informados.",
            ephemeral=True
        )

    set_setting("pix_type", tipo.value)
    set_setting("pix_key", chave.strip())
    set_setting("pix_holder", titular.strip())
    set_setting("pix_bank", banco.strip())

    embed = discord.Embed(
        title="💠 PIX CONFIGURADO",
        description="Dados de pagamento salvos!",
        color=discord.Color.green()
    )

    embed.add_field(
        name="Tipo",
        value=tipo.value
    )

    embed.add_field(
        name="Titular",
        value=titular
    )

    embed.add_field(
        name="Banco",
        value=banco
    )

    embed.add_field(
        name="Chave",
        value=f"||{chave}||",
        inline=False
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# =========================================
# FECHAR ATENDIMENTO
# =========================================

class CloseTicketView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Fechar atendimento",
        emoji="🔒",
        style=discord.ButtonStyle.danger,
        custom_id="nexus_ticket_close"
    )
    async def fechar(self, interaction, button):

        row = db.execute(
            "SELECT user_id FROM tickets WHERE channel_id=?",
            (interaction.channel.id,)
        ).fetchone()

        if not row:
            return await interaction.response.send_message(
                "❌ Atendimento não encontrado.",
                ephemeral=True
            )

        role = interaction.guild.get_role(SUPPORT_ROLE_ID)

        is_owner = interaction.user.id == row[0]

        is_staff = (
            role is not None
            and role in interaction.user.roles
        )

        if not (
            is_owner
            or is_staff
            or admin(interaction)
        ):
            return await interaction.response.send_message(
                "❌ Você não pode fechar este atendimento.",
                ephemeral=True
            )

        await interaction.response.send_message(
            "🔒 Atendimento encerrado. O tópico será apagado.",
            ephemeral=True
        )

        await registrar_log(
            interaction.guild,
            f"🔒 Atendimento encerrado por {interaction.user.mention}"
        )

        db.execute(
            "DELETE FROM tickets WHERE channel_id=?",
            (interaction.channel.id,)
        )
        db.commit()

        await interaction.channel.delete(
            reason="Atendimento encerrado pelo Nexus Store"
        )


# =========================================
# TICKETS TRADICIONAIS (SUPORTE)
# =========================================

class TicketView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Abrir suporte",
        emoji="🎫",
        style=discord.ButtonStyle.primary,
        custom_id="nexus_support_open"
    )
    async def abrir(self, interaction, button):

        guild = interaction.guild

        existing = db.execute(
            "SELECT channel_id FROM tickets WHERE user_id=?",
            (interaction.user.id,)
        ).fetchone()

        if existing:
            try:
                old_channel = await bot.fetch_channel(existing[0])

                return await interaction.response.send_message(
                    f"Você já possui atendimento: {old_channel.mention}",
                    ephemeral=True
                )

            except discord.NotFound:
                db.execute(
                    "DELETE FROM tickets WHERE user_id=?",
                    (interaction.user.id,)
                )
                db.commit()

        category = guild.get_channel(TICKET_CATEGORY_ID)

        if not isinstance(category, discord.CategoryChannel):
            return await interaction.response.send_message(
                "Configure a categoria usando /configurar.",
                ephemeral=True
            )

        role = guild.get_role(SUPPORT_ROLE_ID)

        permissions = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False
            ),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True
            )
        }

        if role:
            permissions[role] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True
            )

        await interaction.response.defer(ephemeral=True)

        try:
            channel = await guild.create_text_channel(
                name=f"ticket-{interaction.user.name}"[:100],
                category=category,
                overwrites=permissions,
                topic=f"nexus_ticket:{interaction.user.id}"
            )

            db.execute(
                "INSERT INTO tickets VALUES (?, ?)",
                (interaction.user.id, channel.id)
            )
            db.commit()

            embed = discord.Embed(
                title="🎫 SUPORTE NEXUS STORE",
                description=(
                    f"Olá {interaction.user.mention}!\n"
                    "Explique como podemos ajudar."
                ),
                color=discord.Color.purple()
            )

            await channel.send(
                content=role.mention if role else None,
                embed=embed,
                view=CloseTicketView()
            )

            await interaction.followup.send(
                f"Ticket criado: {channel.mention}",
                ephemeral=True
            )

            await registrar_log(
                guild,
                f"🎫 Suporte aberto por {interaction.user.mention}"
            )

        except discord.HTTPException:
            await interaction.followup.send(
                "❌ Não consegui criar o atendimento.",
                ephemeral=True
            )


@bot.tree.command(
    name="painel-ticket",
    description="Publicar painel de suporte tradicional"
)
async def painel_ticket(interaction):

    if not admin(interaction):
        return await interaction.response.send_message(
            "❌ Sem permissão.",
            ephemeral=True
        )

    embed = discord.Embed(
        title="🎫 NEXUS STORE | SUPORTE",
        description="Precisa de ajuda? Abra um atendimento!",
        color=discord.Color.purple()
    )

    await interaction.channel.send(
        embed=embed,
        view=TicketView()
    )

    await interaction.response.send_message(
        "✅ Painel publicado!",
        ephemeral=True
    )


# =========================================
# ADICIONAR PRODUTOS
# =========================================

@bot.tree.command(
    name="produto-adicionar",
    description="Adicionar produto à loja"
)
@app_commands.describe(
    nome="Nome do produto",
    preco="Preço em reais",
    descricao="Descrição do produto"
)
async def produto_adicionar(
    interaction,
    nome: str,
    preco: float,
    descricao: str
):

    if not admin(interaction):
        return await interaction.response.send_message(
            "❌ Sem permissão.",
            ephemeral=True
        )

    if preco <= 0 or len(nome) > 100 or len(descricao) > 1000:
        return await interaction.response.send_message(
            "❌ Dados inválidos.",
            ephemeral=True
        )

    db.execute(
        "INSERT INTO products (name, price, description) VALUES (?, ?, ?)",
        (nome, preco, descricao)
    )

    db.commit()

    await interaction.response.send_message(
        f"✅ Produto **{nome}** cadastrado por R$ {preco:.2f}.",
        ephemeral=True
    )


# =========================================
# LISTAR PRODUTOS
# =========================================

@bot.tree.command(
    name="produtos",
    description="Listar produtos cadastrados"
)
async def produtos(interaction):

    products = db.execute(
        "SELECT id, name, price, description FROM products LIMIT 25"
    ).fetchall()

    embed = discord.Embed(
        title="🛒 NEXUS STORE | PRODUTOS",
        color=discord.Color.purple()
    )

    for product in products:
        embed.add_field(
            name=f"{product[1]} — R$ {product[2]:.2f}",
            value=product[3] or "Sem descrição",
            inline=False
        )

    if not products:
        embed.description = "Nenhum produto cadastrado."

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# =========================================
# SISTEMA DE COMPRAS POR TÓPICOS
# =========================================

class BuyButton(discord.ui.Button):

    def __init__(self, product_id, name):

        super().__init__(
            label=name[:80],
            style=discord.ButtonStyle.success,
            custom_id=f"nexus_buy_{product_id}"
        )

        self.product_id = product_id

    async def callback(self, interaction):

        product = db.execute(
            "SELECT name, price, description FROM products WHERE id=?",
            (self.product_id,)
        ).fetchone()

        if not product:
            return await interaction.response.send_message(
                "❌ Produto não encontrado.",
                ephemeral=True
            )

        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(
                "❌ O painel precisa estar em um canal de texto.",
                ephemeral=True
            )

        guild = interaction.guild

        existing = db.execute(
            "SELECT channel_id FROM tickets WHERE user_id=?",
            (interaction.user.id,)
        ).fetchone()

        if existing:

            try:
                old_channel = await bot.fetch_channel(existing[0])

                if isinstance(old_channel, discord.Thread):
                    if old_channel.archived:
                        await old_channel.edit(
                            archived=False,
                            locked=False
                        )

                return await interaction.response.send_message(
                    f"Você já possui um atendimento: {old_channel.mention}",
                    ephemeral=True
                )

            except discord.NotFound:
                db.execute(
                    "DELETE FROM tickets WHERE user_id=?",
                    (interaction.user.id,)
                )
                db.commit()

        await interaction.response.defer(ephemeral=True)

        thread = None

        try:

            # CRIAR TÓPICO PRIVADO
            thread = await interaction.channel.create_thread(
                name=f"compra-{interaction.user.name}"[:100],
                type=discord.ChannelType.private_thread,
                invitable=False,
                auto_archive_duration=1440
            )

            # ADICIONAR COMPRADOR
            await thread.add_user(interaction.user)

            # ADICIONAR ATENDENTES
            role = guild.get_role(SUPPORT_ROLE_ID)

            if role:
                for member in role.members:

                    if member.bot or member.id == interaction.user.id:
                        continue

                    try:
                        await thread.add_user(member)
                    except discord.HTTPException:
                        continue

            # REGISTRAR NO BANCO
            db.execute(
                "INSERT INTO tickets VALUES (?, ?)",
                (interaction.user.id, thread.id)
            )
            db.commit()

            # EMBED DA COMPRA
            embed = discord.Embed(
                title="🛍️ NEXUS STORE | COMPRA",
                description=(
                    f"Olá {interaction.user.mention}!\n\n"
                    f"**Produto:** {product[0]}\n"
                    f"**Preço:** R$ {product[1]:.2f}\n"
                    f"**Descrição:** {product[2] or 'Sem descrição'}\n\n"
                    "Realize o pagamento utilizando os dados abaixo."
                ),
                color=discord.Color.purple()
            )

            # DADOS PIX
            pix_key = get_setting("pix_key")

            if pix_key:

                embed.add_field(
                    name="💠 PAGAMENTO PIX",
                    value=(
                        f"**Tipo:** {get_setting('pix_type')}\n"
                        f"**Chave:** `{pix_key}`\n"
                        f"**Titular:** {get_setting('pix_holder')}\n"
                        f"**Banco:** {get_setting('pix_bank')}\n\n"
                        "Após pagar, envie o comprovante neste tópico."
                    ),
                    inline=False
                )

            else:

                embed.add_field(
                    name="💠 PAGAMENTO",
                    value="PIX ainda não configurado. Entre em contato com o atendimento.",
                    inline=False
                )

            await thread.send(
                content=interaction.user.mention,
                embed=embed,
                view=CloseTicketView()
            )

            await interaction.followup.send(
                f"✅ Sua compra foi iniciada!\n{thread.mention}",
                ephemeral=True
            )

            await registrar_log(
                guild,
                f"🛒 Compra iniciada por {interaction.user.mention}: {product[0]}"
            )

        except discord.Forbidden:

            if thread:
                try:
                    await thread.delete()
                except discord.HTTPException:
                    pass

            await interaction.followup.send(
                "❌ Não tenho permissão para criar tópicos privados ou adicionar membros.",
                ephemeral=True
            )

        except discord.HTTPException as error:

            if thread:
                try:
                    await thread.delete()
                except discord.HTTPException:
                    pass

            db.execute(
                "DELETE FROM tickets WHERE channel_id=?",
                (thread.id if thread else 0,)
            )
            db.commit()

            await interaction.followup.send(
                f"❌ Erro ao criar compra: {error}",
                ephemeral=True
            )


class ShopView(discord.ui.View):

    def __init__(self, products):

        super().__init__(timeout=None)

        for product in products[:25]:
            self.add_item(
                BuyButton(product[0], product[1])
            )


# =========================================
# PAINEL DE VENDAS
# =========================================

@bot.tree.command(
    name="painel-vendas",
    description="Publicar painel de 