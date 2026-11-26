
import os
import io
import re
import sqlite3
import asyncio
import unicodedata
from datetime import datetime
from decimal import Decimal

import discord
from discord.ext import commands
from discord import app_commands
import qrcode

# ==========================================
# NEXUS STORE BOT
# ==========================================

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")
DB_PATH = os.getenv("DATABASE_PATH", "nexus.db")

if not TOKEN:
    raise RuntimeError("Configure DISCORD_TOKEN no Railway.")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


# ==========================================
# BANCO DE DADOS
# ==========================================

def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def initialize():
    with connect() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE COLLATE NOCASE,
            price INTEGER NOT NULL,
            description TEXT DEFAULT '',
            stock INTEGER DEFAULT -1
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            total INTEGER NOT NULL,
            status TEXT DEFAULT 'PENDENTE',
            thread_id INTEGER
        )
        """)


def setting(key, default=None):
    with connect() as con:
        row = con.execute(
            "SELECT value FROM settings WHERE key=?", (key,)
        ).fetchone()
        return row["value"] if row else default


def save_setting(key, value):
    with connect() as con:
        con.execute("""
        INSERT INTO settings(key,value) VALUES(?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """, (key, str(value)))


def money(value):
    return f"R$ {value / 100:.2f}".replace(".", ",")


def parse_price(value):
    value = value.replace("R$", "").replace(" ", "")
    if "," in value:
        value = value.replace(".", "").replace(",", ".")
    price = Decimal(value).quantize(Decimal("0.01"))
    if price <= 0:
        raise ValueError("Preço inválido.")
    return int(price * 100)


def is_admin(member):
    if not isinstance(member, discord.Member):
        return False

    if member.guild_permissions.administrator:
        return True

    role_id = setting("admin_role")
    return bool(
        role_id and
        any(r.id == int(role_id) for r in member.roles)
    )


def admin_check():
    async def check(interaction):
        if not is_admin(interaction.user):
            raise app_commands.CheckFailure(
                "Você não tem permissão para usar este comando."
            )
        return True
    return app_commands.check(check)


# ==========================================
# SISTEMA PIX
# ==========================================

def tlv(tag, value):
    value = str(value)
    return f"{tag}{len(value.encode('utf-8')):02d}{value}"


def crc16(payload):
    crc = 0xFFFF

    for byte in payload.encode("utf-8"):
        crc ^= byte << 8

        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF

    return f"{crc:04X}"


def pix_payload(key, holder, city, cents):
    holder = unicodedata.normalize(
        "NFKD", holder
    ).encode("ascii", "ignore").decode()

    city = unicodedata.normalize(
        "NFKD", city
    ).encode("ascii", "ignore").decode()

    holder = re.sub(r"[^A-Za-z0-9 ]", "", holder)[:25]
    city = re.sub(r"[^A-Za-z0-9 ]", "", city)[:15]

    account = (
        tlv("00", "br.gov.bcb.pix") +
        tlv("01", key) +
        tlv("02", "Nexus Store")
    )

    payload = (
        tlv("00", "01") +
        tlv("01", "12") +
        tlv("26", account) +
        tlv("52", "0000") +
        tlv("53", "986") +
        tlv("54", f"{cents / 100:.2f}") +
        tlv("58", "BR") +
        tlv("59", holder or "NEXUS STORE") +
        tlv("60", city or "ARACAJU") +
        tlv("62", tlv("05", "***")) +
        "6304"
    )

    return payload + crc16(payload)


async def send_pix(channel, cents, ephemeral=False):
    key = setting("pix_key")
    holder = setting("pix_holder")
    city = setting("pix_city", "ARACAJU")

    if not key or not holder:
        raise ValueError("O PIX ainda não foi configurado.")

    payload = pix_payload(key, holder, city, cents)

    qr = qrcode.make(payload)
    buffer = io.BytesIO()
    qr.save(buffer, format="PNG")
    buffer.seek(0)

    file = discord.File(buffer, filename="pix.png")

    embed = discord.Embed(
        title="Pagamento PIX",
        description=(
            f"**Valor:** {money(cents)}\n"
            f"**Titular:** {holder}\n"
            f"**Chave:** `{key}`\n\n"
            "Escaneie o QR Code ou copie o código abaixo.\n"
            "Depois envie o comprovante neste atendimento."
        ),
        color=discord.Color.blurple()
    )

    embed.set_image(url="attachment://pix.png")
    embed.add_field(
        name="PIX copia e cola",
        value=f"```{payload}```",
        inline=False
    )

    await channel.send(
        embed=embed,
        file=file,
        ephemeral=ephemeral
    )


# ==========================================
# ATENDIMENTO POR TÓPICOS
# ==========================================

async def create_thread(guild, user, name):
    channel_id = setting("support_channel")

    if not channel_id:
        raise ValueError("Configure o canal com /configurar.")

    channel = guild.get_channel(int(channel_id))

    if not isinstance(channel, discord.TextChannel):
        raise ValueError("Canal de atendimento inválido.")

    thread = await channel.create_thread(
        name=name[:100],
        type=discord.ChannelType.private_thread,
        invitable=False,
        auto_archive_duration=1440
    )

    try:
        await thread.add_user(user)
    except Exception:
        await thread.delete()
        raise ValueError(
            "Não consegui adicionar o comprador ao tópico. "
            "Confira as permissões do bot."
        )

    return thread


# ==========================================
# PAINEL DE VENDAS
# ==========================================

class StorePanel(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Comprar / Atendimento",
        emoji="🛒",
        style=discord.ButtonStyle.primary,
        custom_id="nexus:comprar"
    )
    async def comprar_button(self, interaction, button):
        await interaction.response.defer(ephemeral=True)

        try:
            thread = await create_thread(
                interaction.guild,
                interaction.user,
                f"atendimento-{interaction.user.id}"
            )

            await thread.send(
                f"Olá {interaction.user.mention}!\n\n"
                "**Bem-vindo à Nexus Store!**\n"
                "Use `/listar_produtos` para consultar os produtos.\n"
                "Use `/comprar` para realizar seu pedido.\n"
                "Use `/fechar` para encerrar o atendimento."
            )

            await interaction.followup.send(
                f"Atendimento criado: {thread.mention}",
                ephemeral=True
            )

        except Exception as error:
            await interaction.followup.send(
                str(error), ephemeral=True
            )


# ==========================================
# INICIALIZAÇÃO
# ==========================================

@bot.event
async def on_ready():
    initialize()
    bot.add_view(StorePanel())

    try:
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
        else:
            await bot.tree.sync()

        print("Comandos sincronizados!")

    except Exception as error:
        print("Erro de sincronização:", error)

    print(f"Nexus Store online: {bot.user}")


@bot.tree.error
async def command_error(interaction, error):
    message = str(error)

    if isinstance(error, app_commands.CheckFailure):
        message = str(error) or "Sem permissão."
    else:
        print(repr(error))
        message = "Erro ao executar comando. Verifique as permissões."

    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


# ==========================================
# CONFIGURAÇÕES
# ==========================================

@bot.tree.command(name="configurar", description="Configurar atendimento e equipe")
@admin_check()
async def configurar(
    interaction: discord.Interaction,
    canal: discord.TextChannel,
    cargo: discord.Role
):
    save_setting("support_channel", canal.id)
    save_setting("admin_role", cargo.id)

    await interaction.response.send_message(
        f"Canal: {canal.mention}\nCargo: {cargo.mention}",
        ephemeral=True
    )


@bot.tree.command(name="configurar_pix", description="Configurar chave PIX")
@admin_check()
async def configurar_pix(
    interaction: discord.Interaction,
    chave: str,
    titular: str,
    cidade: str = "ARACAJU"
):
    if not 1 <= len(chave) <= 100:
        await interaction.response.send_message(
            "Chave inválida.", ephemeral=True
        )
        return

    if not 1 <= len(titular) <= 25 or not 1 <= len(cidade) <= 15:
        await interaction.response.send_message(
            "Titular ou cidade com tamanho inválido.",
            ephemeral=True
        )
        return

    save_setting("pix_key", chave.strip())
    save_setting("pix_holder", titular.strip())
    save_setting("pix_city", cidade.strip())

    await interaction.response.send_message(
        "✅ Chave PIX configurada com sucesso!",
        ephemeral=True
    )


@bot.tree.command(name="ver_pix", description="Consultar PIX cadastrado")
@admin_check()
async def ver_pix(interaction):
    key = setting("pix_key")
    holder = setting("pix_holder")

    if not key:
        await interaction.response.send_message(
            "Nenhuma chave cadastrada.", ephemeral=True
        )
        return

    await interaction.response.send_message(
        f"Chave: `{key}`\nTitular: {holder}",
        ephemeral=True
    )


@bot.tree.command(name="remover_pix", description="Remover PIX")
@admin_check()
async def remover_pix(interaction):
    with connect() as con:
        con.execute(
            "DELETE FROM settings WHERE key IN "
            "('pix_key','pix_holder','pix_city')"
        )

    await interaction.response.send_message(
        "PIX removido.", ephemeral=True
    )


@bot.tree.command(name="pix", description="Gerar cobrança PIX")
async def pix(
    interaction: discord.Interaction,
    valor: str
):
    try:
        cents = parse_price(valor)
        await interaction.response.defer(ephemeral=True)
        await send_pix(interaction.followup, cents, ephemeral=True)

    except Exception as error:
        message = f"Erro: {error}"
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


# ==========================================
# PRODUTOS
# ==========================================

@bot.tree.command(name="produto", description="Cadastrar produto")
@admin_check()
async def produto(
    interaction: discord.Interaction,
    nome: str,
    preco: str,
    descricao: str = "",
    estoque: int = -1
):
    if estoque < -1:
        await interaction.response.send_message(
            "Estoque inválido.", ephemeral=True
        )
        return

    try:
        cents = parse_price(preco)
    except Exception as error:
        await interaction.response.send_message(
            str(error), ephemeral=True
        )
        return

    with connect() as con:
        con.execute("""
        INSERT INTO products(name,price,description,stock)
        VALUES(?,?,?,?)
        ON CONFLICT(name) DO UPDATE SET
        price=excluded.price,
        description=excluded.description,
        stock=excluded.stock
        """, (nome, cents, descricao, estoque))

    await interaction.response.send_message(
        f"Produto **{nome}** cadastrado!\n"
        f"Preço: {money(cents)}",
        ephemeral=True
    )


@bot.tree.command(name="listar_produtos", description="Listar produtos")
async def listar_produtos(interaction):
    with connect() as con:
        products = con.execute(
            "SELECT * FROM products ORDER BY name"
        ).fetchall()

    if not products:
        await interaction.response.send_message(
            "Nenhum produto cadastrado.", ephemeral=True
        )
        return

    embed = discord.Embed(
        title="NEXUS STORE",
        description="Confira nossos produtos:",
        color=discord.Color.blurple()
    )

    for p in products[:25]:
        stock = "Ilimitado" if p["stock"] == -1 else p["stock"]

        embed.add_field(
            name=f'{p["name"]} - {money(p["price"])}',
            value=f'{p["description"]}\nEstoque: {stock}',
            inline=False
        )

    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="estoque", description="Alterar estoque")
@admin_check()
async def estoque(
    interaction: discord.Interaction,
    nome: str,
    quantidade: int
):
    if quantidade < -1:
        await interaction.response.send_message(
            "Use -1 para estoque ilimitado.", ephemeral=True
        )
        return

    with connect() as con:
        result = con.execute(
            "UPDATE products SET stock=? WHERE name=? COLLATE NOCASE",
            (quantidade, nome)
        )

    if result.rowcount == 0:
        await interaction.response.send_message(
            "Produto não encontrado.", ephemeral=True
        )
        return

    await interaction.response.send_message(
        "Estoque atualizado!", ephemeral=True
    )


# ==========================================
# PAINEL
# ==========================================

@bot.tree.command(name="painel", description="Publicar painel de vendas")
@admin_check()
async def painel(
    interaction: discord.Interaction,
    titulo: str = "Nexus Store",
    descricao: str = "Clique abaixo para comprar.",
    banner: str = ""
):
    embed = discord.Embed(
        title=titulo,
        description=descricao,
        color=discord.Color.blurple()
    )

    if banner:
        if not banner.startswith(("https://", "http://")):
            await interaction.response.send_message(
                "Informe um link de imagem válido.", ephemeral=True
            )
            return
        embed.set_image(url=banner)

    embed.set_footer(text="Nexus Store | Atendimento")

    await interaction.channel.send(
        embed=embed,
        view=StorePanel()
    )

    await interaction.response.send_message(
        "Painel publicado!", ephemeral=True
    )


# ==========================================
# COMPRAS
# ==========================================

@bot.tree.command(name="comprar", description="Comprar um produto")
async def comprar(
    interaction: discord.Interaction,
    produto: str,
    quantidade: app_commands.Range[int, 1, 99] = 1
):
    await interaction.response.defer(ephemeral=True)

    if not setting("pix_key"):
        await interaction.followup.send(
            "A loja ainda não configurou o PIX.", ephemeral=True
        )
        return

    with connect() as con:
        p = con.execute(
            "SELECT * FROM products WHERE name=? COLLATE NOCASE",
            (produto,)
        ).fetchone()

        if not p:
            await interaction.followup.send(
                "Produto não encontrado.", ephemeral=True
            )
            return

        if p["stock"] != -1 and p["stock"] < quantidade:
            await interaction.followup.send(
                "Estoque insuficiente.", ephemeral=True
            )
            return

        total = p["price"] * quantidade

        if p["stock"] != -1:
            con.execute(
                "UPDATE products SET stock=stock-? WHERE id=?",
                (quantidade, p["id"])
            )

        cursor = con.execute("""
        INSERT INTO orders(user_id,product,quantity,total)
        VALUES(?,?,?,?)
        """, (interaction.user.id, p["name"], quantidade, total))

        order_id = cursor.lastrowid

    try:
        thread = await create_thread(
            interaction.guild,
            interaction.user,
            f"pedido-{order_id}-{interaction.user.id}"
        )

        with connect() as con:
            con.execute(
                "UPDATE orders SET thread_id=? WHERE id=?",
                (thread.id, order_id)
            )

        await thread.send(
            f"{interaction.user.mention}\n"
            f"**PEDIDO #{order_id}**\n\n"
            f"Produto: {p['name']}\n"
            f"Quantidade: {quantidade}\n"
            f"Total: **{money(total)}**\n\n"
            "Faça o pagamento e envie o comprovante."
        )

        await send_pix(thread, total)

        await interaction.followup.send(
            f"Pedido criado: {thread.mention}",
            ephemeral=True
        )

    except Exception as error:
        with connect() as con:
            if p["stock"] != -1:
                con.execute(
                    "UPDATE products SET stock=stock+? WHERE id=?",
                    (quantidade, p["id"])
                )
            con.execute(
                "DELETE FROM orders WHERE id=?", (order_id,)
            )

        await interaction.followup.send(
            f"Não consegui criar o pedido: {error}",
            ephemeral=True
        )


# ==========================================
# APROVAÇÃO DE PAGAMENTO
# ==========================================

@bot.tree.command(name="aprovar", description="Aprovar pagamento")
@admin_check()
async def aprovar(
    interaction: discord.Interaction,
    pedido_id: int
):
    with connect() as con:
        order = con.execute(
            "SELECT * FROM orders WHERE id=?", (pedido_id,)
        ).fetchone()

        if not order:
            await interaction.response.send_message(
                "Pedido não encontrado.", ephemeral=True
            )
            return

        if order["status"] != "PENDENTE":
            await interaction.response.send_message(
                "Pedido já processado.", ephemeral=True
            )
            return

        con.execute(
            "UPDATE orders SET status='APROVADO' WHERE id=?",
            (pedido_id,)
        )

    await interaction.response.send_message(
        f"Pedido #{pedido_id} aprovado!", ephemeral=True
    )

    if order["thread_id"]:
        try:
            thread = await interaction.guild.fetch_channel(
                order["thread_id"]
            )
            await thread.send(
                "✅ Pagamento confirmado pela equipe!"
            )
        except (discord.NotFound, discord.Forbidden):
            pass


@bot.tree.command(name="rejeitar", description="Rejeitar pagamento")
@admin_check()
async def rejeitar(
    interaction: discord.Interaction,
    pedido_id: int,
    motivo: str = "Pagamento não confirmado"
):
    with connect() as con:
        order = con.execute(
            "SELECT * FROM orders WHERE id=?", (pedido_id,)
        ).fetchone()

        
        if not order or order["status"] != "PENDENTE":
            await interaction.response.send_message(
                "Pedido não encontrado ou já processado.",
                ephemeral=True
            )
            return