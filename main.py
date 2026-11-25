
import os
import sqlite3
import discord
from discord.ext import commands
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
SUPPORT_ROLE_ID = 0
TICKET_CATEGORY_ID = 0
LOG_CHANNEL_ID = 0

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

db = sqlite3.connect("nexus.db")
cursor = db.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    price REAL,
    description TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS tickets (
    user_id INTEGER,
    channel_id INTEGER
)
""")
db.commit()


def admin(interaction):
    return interaction.user.guild_permissions.administrator


@bot.event
async def on_ready():
    await bot.tree.sync()
    print(f"NEXUS STORE ONLINE: {bot.user}")


# CONFIGURAÇÕES

@bot.tree.command(name="configurar", description="Configurar o sistema da loja")
@app_commands.describe(
    cargo="ID do cargo de atendimento",
    categoria="ID da categoria de tickets",
    logs="ID do canal de logs"
)
async def configurar(interaction: discord.Interaction,
                     cargo: str,
                     categoria: str,
                     logs: str):

    if not admin(interaction):
        return await interaction.response.send_message(
            "❌ Sem permissão.", ephemeral=True
        )

    global SUPPORT_ROLE_ID, TICKET_CATEGORY_ID, LOG_CHANNEL_ID

    SUPPORT_ROLE_ID = int(cargo)
    TICKET_CATEGORY_ID = int(categoria)
    LOG_CHANNEL_ID = int(logs)

    embed = discord.Embed(
        title="⚙️ NEXUS STORE",
        description="Configurações atualizadas com sucesso!",
        color=discord.Color.purple()
    )

    await interaction.response.send_message(embed=embed, ephemeral=True)


# TICKETS

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Abrir atendimento",
        emoji="🎫",
        style=discord.ButtonStyle.primary,
        custom_id="nexus_ticket_open"
    )
    async def abrir(self, interaction: discord.Interaction, button):

        guild = interaction.guild
        existing = discord.utils.get(
            guild.text_channels,
            topic=f"nexus_ticket:{interaction.user.id}"
        )

        if existing:
            return await interaction.response.send_message(
                f"Você já possui um ticket: {existing}",
                ephemeral=True
            )

        category = guild.get_channel(TICKET_CATEGORY_ID)

        if not isinstance(category, discord.CategoryChannel):
            return await interaction.response.send_message(
                "Configure uma categoria válida com /configurar.",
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

        channel = await guild.create_text_channel(
            name=f"ticket-{interaction.user.name}",
            category=category,
            overwrites=permissions,
            topic=f"nexus_ticket:{interaction.user.id}"
        )

        cursor.execute(
            "INSERT INTO tickets VALUES (?, ?)",
            (interaction.user.id, channel.id)
        )
        db.commit()

        embed = discord.Embed(
            title="🎫 Atendimento iniciado",
            description=f"Olá {interaction.user.mention}!\nExplique como podemos ajudar.",
            color=discord.Color.purple()
        )

        await channel.send(
            content=role.mention if role else None,
            embed=embed,
            view=CloseTicketView()
        )

        await interaction.response.send_message(
            f"Ticket criado: {channel}",
            ephemeral=True
        )


class CloseTicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Fechar ticket",
        emoji="🔒",
        style=discord.ButtonStyle.danger,
        custom_id="nexus_ticket_close"
    )
    async def fechar(self, interaction: discord.Interaction, button):

        row = cursor.execute(
            "SELECT user_id FROM tickets WHERE channel_id=?",
            (interaction.channel.id,)
        ).fetchone()

        if not row:
            return await interaction.response.send_message(
                "Ticket não encontrado.", ephemeral=True
            )

        role = interaction.guild.get_role(SUPPORT_ROLE_ID)

        if interaction.user.id != row[0] and not (
            role and role in interaction.user.roles
        ) and not admin(interaction):
            return await interaction.response.send_message(
                "Você não pode fechar este ticket.",
                ephemeral=True
            )

        cursor.execute(
            "DELETE FROM tickets WHERE channel_id=?",
            (interaction.channel.id,)
        )
        db.commit()

        await interaction.response.send_message(
            "🔒 Ticket encerrado."
        )

        await interaction.channel.delete(delay=5)


@bot.tree.command(name="painel-ticket", description="Publicar painel de tickets")
async def painel_ticket(interaction: discord.Interaction):

    if not admin(interaction):
        return await interaction.response.send_message(
            "Sem permissão.", ephemeral=True
        )

    embed = discord.Embed(
        title="🎫 NEXUS STORE | SUPORTE",
        description="Precisa de ajuda? Abra um ticket abaixo!",
        color=discord.Color.purple()
    )

    await interaction.channel.send(
        embed=embed,
        view=TicketView()
    )

    await interaction.response.send_message(
        "Painel publicado!", ephemeral=True
    )


# PRODUTOS

@bot.tree.command(name="produto-adicionar", description="Adicionar produto")
@app_commands.describe(
    nome="Nome do produto",
    preco="Preço em reais",
    descricao="Descrição do produto"
)
async def produto_adicionar(
    interaction: discord.Interaction,
    nome: str,
    preco: float,
    descricao: str
):

    if not admin(interaction):
        return await interaction.response.send_message(
            "Sem permissão.", ephemeral=True
        )

    if preco <= 0:
        return await interaction.response.send_message(
            "Preço inválido.", ephemeral=True
        )

    cursor.execute(
        "INSERT INTO products (name, price, description) VALUES (?, ?, ?)",
        (nome, preco, descricao)
    )
    db.commit()

    await interaction.response.send_message(
        f"✅ Produto **{nome}** cadastrado por R$ {preco:.2f}.",
        ephemeral=True
    )


@bot.tree.command(name="produtos", description="Listar produtos")
async def produtos(interaction: discord.Interaction):

    products = cursor.execute(
        "SELECT id, name, price, description FROM products"
    ).fetchall()

    embed = discord.Embed(
        title="🛒 NEXUS STORE | PRODUTOS",
        color=discord.Color.purple()
    )

    for product in products:
        embed.add_field(
            name=f"{product[1]} — R$ {product[2]:.2f}",
            value=product[3],
            inline=False
        )

    if not products:
        embed.description = "Nenhum produto cadastrado."

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# PAINEL DE VENDAS

class ShopView(discord.ui.View):
    def __init__(self, products):
        super().__init__(timeout=None)

        for product in products[:25]:
            self.add_item(
                BuyButton(product[0], product[1])
            )


class BuyButton(discord.ui.Button):
    def __init__(self, product_id, name):
        super().__init__(
            label=name[:80],
            style=discord.ButtonStyle.success,
            custom_id=f"nexus_buy_{product_id}"
        )
        self.product_id = product_id

    async def callback(self, interaction):

        product = cursor.execute(
            "SELECT name, price, description FROM products WHERE id=?",
            (self.product_id,)
        ).fetchone()

        if not product:
            return await interaction.response.send_message(
                "Produto não encontrado.", ephemeral=True
            )

        embed = discord.Embed(
            title="🛒 Solicitação de compra",
            description=(
                f"**Produto:** {product[0]}\n"
                f"**Preço:** R$ {product[1]:.2f}\n"
                f"**Descrição:** {product[2]}\n\n"
                "Entre em contato com o atendimento para concluir o pagamento."
            ),
            color=discord.Color.green()
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )


@bot.tree.command(name="painel-vendas", description="Publicar painel de vendas")
async def painel_vendas(
    interaction: discord.Interaction,
    banner: str = None
):

    if not admin(interaction):
        return await interaction.response.send_message(
            "Sem permissão.", ephemeral=True
        )

    products = cursor.execute(
        "SELECT id, name, price, description FROM products"
    ).fetchall()

    embed = discord.Embed(
        title="🛍️ NEXUS STORE",
        description="Bem-vindo à nossa loja!\nEscolha um produto abaixo.",
        color=discord.Color.purple()
    )

    if banner:
        embed.set_image(url=banner)

    await interaction.channel.send(
        embed=embed,
        view=ShopView(products)
    )

    await interaction.response.send_message(
        "Painel publicado!", ephemeral=True
    )


# LOGS

async def registrar_log(guild, mensagem):

    if LOG_CHANNEL_ID == 0:
        return

    channel = guild.get_channel(LOG_CHANNEL_ID)

    if channel:
        await channel.send(mensagem)


# AJUDA

@bot.tree.command(name="ajuda", description="Comandos do Nexus Store")
async def ajuda(interaction: discord.Interaction):

    embed = discord.Embed(
        title="🚀 NEXUS STORE | COMANDOS",
        description=(
            "/configurar\n"
            "/painel-ticket\n"
            "/painel-vendas\n"
            "/produto-adicionar\n"
            "/produtos\n"
            "/ajuda"
        ),
        color=discord.Color.purple()
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


if not TOKEN:
    raise RuntimeError("Configure DISCORD_TOKEN nas variáveis do Railway.")

bot.add_view(TicketView())
bot.add_view(CloseTicketView())

bot.run(TOKEN)
