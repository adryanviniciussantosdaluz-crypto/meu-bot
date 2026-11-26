import os
import re
import sqlite3
import unicodedata
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone

import discord
from discord.ext import commands
from discord import app_commands

# ============================================================
# NEXUS STORE BOT - VENDAS + TICKETS
# Python 3.11+ | discord.py 2.4+
# PIX copia e cola: sem geração de QR Code.
# ============================================================

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")
DB_PATH = os.getenv("DATABASE_PATH", "nexus.db")

if not TOKEN:
    raise RuntimeError("Configure a variável DISCORD_TOKEN no Railway.")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


# ============================================================
# BANCO DE DADOS
# ============================================================

def connect():
    con = sqlite3.connect(DB_PATH, timeout=30)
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
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                price INTEGER NOT NULL,
                description TEXT DEFAULT '',
                stock INTEGER NOT NULL DEFAULT -1,
                active INTEGER NOT NULL DEFAULT 1
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                product TEXT NOT NULL DEFAULT '',
                product_name TEXT NOT NULL,
                unit_price INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                total INTEGER NOT NULL,
                coupon TEXT DEFAULT '',
                discount INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'PENDENTE',
                thread_id INTEGER,
                order_message_id INTEGER,
                created_at TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS coupons (
                code TEXT PRIMARY KEY COLLATE NOCASE,
                percent INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            )
        """)
        # Migração segura para bancos criados por versões anteriores.
        columns = {
            row["name"] for row in con.execute("PRAGMA table_info(orders)")
        }
        additions = {
            "product_id": "INTEGER NOT NULL DEFAULT 0",
            "product": "TEXT NOT NULL DEFAULT ''",
            "product_name": "TEXT NOT NULL DEFAULT ''",
            "order_message_id": "INTEGER",
            "unit_price": "INTEGER NOT NULL DEFAULT 0",
            "coupon": "TEXT DEFAULT ''",
            "discount": "INTEGER NOT NULL DEFAULT 0",
            "created_at": "TEXT NOT NULL DEFAULT ''",
        }
        for column, definition in additions.items():
            if column not in columns:
                con.execute(f"ALTER TABLE orders ADD COLUMN {column} {definition}")


def setting(key, default=None):
    with connect() as con:
        row = con.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default


def save_setting(key, value):
    with connect() as con:
        con.execute("""
            INSERT INTO settings(key, value) VALUES(?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (key, str(value)))


def money(cents):
    return f"R$ {cents / 100:.2f}".replace(".", ",")


def parse_price(value):
    value = str(value).strip().upper().replace("R$", "").replace(" ", "")
    if "," in value:
        value = value.replace(".", "").replace(",", ".")
    amount = Decimal(value).quantize(Decimal("0.01"))
    if amount <= 0:
        raise ValueError("O preço precisa ser maior que zero.")
    return int(amount * 100)


def is_admin(member):
    if not isinstance(member, discord.Member):
        return False
    if member.guild_permissions.administrator:
        return True
    role_id = setting("admin_role")
    return bool(
        role_id and any(role.id == int(role_id) for role in member.roles)
    )


def admin_check():
    async def predicate(interaction: discord.Interaction):
        if not is_admin(interaction.user):
            raise app_commands.CheckFailure(
                "Você não tem permissão para usar este comando."
            )
        return True
    return app_commands.check(predicate)


def safe_name(text):
    text = re.sub(r"[^a-zA-Z0-9-]", "-", text.lower())
    text = re.sub(r"-+", "-", text).strip("-")
    return (text or "atendimento")[:75]


async def create_private_thread(guild, user, thread_name, setting_key):
    channel_id = setting(setting_key)
    if not channel_id:
        raise ValueError("Canal não configurado. Use /configurar_canais.")

    parent = guild.get_channel(int(channel_id))
    if not isinstance(parent, discord.TextChannel):
        raise ValueError("O canal configurado não é um canal de texto válido.")

    thread = await parent.create_thread(
        name=safe_name(thread_name),
        type=discord.ChannelType.private_thread,
        invitable=False,
        auto_archive_duration=1440
    )
    try:
        await thread.add_user(user)
    except Exception:
        try:
            await thread.delete()
        except Exception:
            pass
        raise ValueError(
            "Não consegui adicionar você ao atendimento. "
            "Confira as permissões do bot."
        )
    return thread


# ============================================================
# PIX COPIA E COLA - SEM QR CODE
# ============================================================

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
    holder = unicodedata.normalize("NFKD", holder).encode(
        "ascii", "ignore"
    ).decode()
    city = unicodedata.normalize("NFKD", city).encode(
        "ascii", "ignore"
    ).decode()

    holder = re.sub(r"[^A-Za-z0-9 ]", "", holder)[:25] or "NEXUS STORE"
    city = re.sub(r"[^A-Za-z0-9 ]", "", city)[:15] or "ARACAJU"

    merchant_account = (
        tlv("00", "br.gov.bcb.pix")
        + tlv("01", key)
        + tlv("02", "Nexus Store")
    )
    payload = (
        tlv("00", "01")
        + tlv("01", "12")
        + tlv("26", merchant_account)
        + tlv("52", "0000")
        + tlv("53", "986")
        + tlv("54", f"{cents / 100:.2f}")
        + tlv("58", "BR")
        + tlv("59", holder)
        + tlv("60", city)
        + tlv("62", tlv("05", "***"))
        + "6304"
    )
    return payload + crc16(payload)


async def send_pix(channel, cents):
    key = setting("pix_key")
    holder = setting("pix_holder")
    city = setting("pix_city", "ARACAJU")

    if not key or not holder:
        raise ValueError("O PIX ainda não foi configurado. Use /configurar_pix.")

    payload = pix_payload(key, holder, city, cents)
    embed = discord.Embed(
        title="💠 Pagamento via PIX",
        description=(
            f"**Valor:** {money(cents)}\n"
            f"**Titular:** {holder}\n"
            f"**Chave PIX:** `{key}`\n\n"
            "Copie o código abaixo e cole no aplicativo do seu banco. "
            "Depois, envie o comprovante neste atendimento."
        ),
        color=discord.Color.blurple()
    )
    embed.add_field(
        name="PIX copia e cola",
        value=f"```{payload}```",
        inline=False
    )
    embed.set_footer(text="Nexus Store • Confira o valor antes de pagar")
    await channel.send(embed=embed)


# ============================================================
# EMBEDS DE PEDIDO
# ============================================================

def order_embed(order):
    total_before = order["unit_price"] * order["quantity"]
    embed = discord.Embed(
        title=f"🛒 Pedido #{order['id']}",
        description="Confira os dados do seu pedido abaixo.",
        color=discord.Color.blurple()
    )
    embed.add_field(name="Produto", value=order["product_name"], inline=False)
    embed.add_field(name="Quantidade", value=str(order["quantity"]), inline=True)
    embed.add_field(name="Preço unitário", value=money(order["unit_price"]), inline=True)
    embed.add_field(name="Subtotal", value=money(total_before), inline=True)
    if order["discount"]:
        embed.add_field(
            name=f"Desconto ({order['coupon']})",
            value=f"- {money(order['discount'])}",
            inline=True
        )
    embed.add_field(name="Total à vista", value=f"**{money(order['total'])}**", inline=False)
    embed.add_field(name="Status", value=order["status"], inline=True)
    embed.set_footer(text="Nexus Store • Atendimento de compras")
    return embed


def get_order(order_id):
    with connect() as con:
        return con.execute(
            "SELECT * FROM orders WHERE id = ?", (order_id,)
        ).fetchone()


async def refresh_order_message(interaction, order_id):
    order = get_order(order_id)
    if not order or not order["thread_id"] or not order["order_message_id"]:
        return
    thread = await interaction.guild.fetch_channel(order["thread_id"])
    message = await thread.fetch_message(order["order_message_id"])
    await message.edit(embed=order_embed(order), view=OrderView(order_id))


# ============================================================
# MODAIS DO PEDIDO
# ============================================================

class QuantityModal(discord.ui.Modal):
    def __init__(self, order_id):
        super().__init__(title="Editar quantidade")
        self.order_id = order_id
        self.quantity = discord.ui.TextInput(
            label="Nova quantidade",
            placeholder="Exemplo: 2",
            min_length=1,
            max_length=2
        )
        self.add_item(self.quantity)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            quantity = int(str(self.quantity.value))
            if not 1 <= quantity <= 99:
                raise ValueError
        except ValueError:
            await interaction.response.send_message(
                "Informe uma quantidade entre 1 e 99.", ephemeral=True
            )
            return

        with connect() as con:
            order = con.execute(
                "SELECT * FROM orders WHERE id = ?", (self.order_id,)
            ).fetchone()
            if not order or order["user_id"] != interaction.user.id:
                await interaction.response.send_message(
                    "Pedido não encontrado ou não pertence a você.", ephemeral=True
                )
                return
            if order["status"] != "PENDENTE":
                await interaction.response.send_message(
                    "Esse pedido já foi processado.", ephemeral=True
                )
                return

            product = con.execute(
                "SELECT * FROM products WHERE id = ?", (order["product_id"],)
            ).fetchone()
            difference = quantity - order["quantity"]

            if product and product["stock"] != -1:
                if difference > 0 and product["stock"] < difference:
                    await interaction.response.send_message(
                        "Estoque insuficiente para essa quantidade.", ephemeral=True
                    )
                    return
                con.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ?",
                    (difference, product["id"])
                )

            subtotal = order["unit_price"] * quantity
            discount = int(subtotal * (
                (order["discount"] / max(order["unit_price"] * order["quantity"], 1))
            )) if order["discount"] else 0
            total = max(0, subtotal - discount)
            con.execute("""
                UPDATE orders SET quantity = ?, total = ?, discount = ?
                WHERE id = ?
            """, (quantity, total, discount, self.order_id))

        await interaction.response.send_message(
            "Quantidade atualizada. Confira o resumo do pedido.",
            ephemeral=True
        )
        try:
            await refresh_order_message(interaction, self.order_id)
        except Exception:
            pass


class CouponModal(discord.ui.Modal):
    def __init__(self, order_id):
        super().__init__(title="Aplicar cupom")
        self.order_id = order_id
        self.code = discord.ui.TextInput(
            label="Código do cupom",
            placeholder="Exemplo: NEXUS10",
            min_length=2,
            max_length=30
        )
        self.add_item(self.code)

    async def on_submit(self, interaction: discord.Interaction):
        code = str(self.code.value).strip().upper()
        with connect() as con:
            order = con.execute(
                "SELECT * FROM orders WHERE id = ?", (self.order_id,)
            ).fetchone()
            coupon = con.execute(
                "SELECT * FROM coupons WHERE code = ? AND active = 1", (code,)
            ).fetchone()

            if not order or order["user_id"] != interaction.user.id:
                await interaction.response.send_message(
                    "Pedido não encontrado ou não pertence a você.", ephemeral=True
                )
                return
            if order["status"] != "PENDENTE":
                await interaction.response.send_message(
                    "Esse pedido já foi processado.", ephemeral=True
                )
                return
            if not coupon:
                await interaction.response.send_message(
                    "Cupom inválido ou desativado.", ephemeral=True
                )
                return

            subtotal = order["unit_price"] * order["quantity"]
            discount = int(subtotal * coupon["percent"] / 100)
            total = subtotal - discount
            con.execute("""
                UPDATE orders SET coupon = ?, discount = ?, total = ?
                WHERE id = ?
            """, (code, discount, total, self.order_id))

        await interaction.response.send_message(
            f"Cupom aplicado! Desconto de {coupon['percent']}%.",
            ephemeral=True
        )
        try:
            await refresh_order_message(interaction, self.order_id)
        except Exception:
            pass


# ============================================================
# BOTÕES DO PEDIDO
# ============================================================

class OrderView(discord.ui.View):
    def __init__(self, order_id):
        super().__init__(timeout=None)
        self.order_id = order_id

        pay = discord.ui.Button(
            label="Ir para o Pagamento",
            emoji="💳",
            style=discord.ButtonStyle.success,
            custom_id=f"nexus:order:pay:{order_id}"
        )
        edit = discord.ui.Button(
            label="Editar Quantidade",
            emoji="✏️",
            style=discord.ButtonStyle.primary,
            custom_id=f"nexus:order:quantity:{order_id}"
        )
        coupon = discord.ui.Button(
            label="Usar Cupom",
            emoji="🏷️",
            style=discord.ButtonStyle.secondary,
            custom_id=f"nexus:order:coupon:{order_id}"
        )
        cancel = discord.ui.Button(
            label="Cancelar",
            emoji="🗑️",
            style=discord.ButtonStyle.danger,
            custom_id=f"nexus:order:cancel:{order_id}"
        )
        pay.callback = self.pay_callback
        edit.callback = self.edit_callback
        coupon.callback = self.coupon_callback
        cancel.callback = self.cancel_callback
        self.add_item(pay)
        self.add_item(edit)
        self.add_item(coupon)
        self.add_item(cancel)

    async def pay_callback(self, interaction):
        order = get_order(self.order_id)
        if not order or order["user_id"] != interaction.user.id:
            await interaction.response.send_message("Pedido não encontrado.", ephemeral=True)
            return
        if order["status"] != "PENDENTE":
            await interaction.response.send_message("Esse pedido já foi processado.", ephemeral=True)
            return
        if not order["thread_id"]:
            await interaction.response.send_message("Atendimento do pedido não encontrado.", ephemeral=True)
            return
        try:
            thread = await interaction.guild.fetch_channel(order["thread_id"])
            await send_pix(thread, order["total"])
            await interaction.response.send_message(
                "PIX enviado no atendimento. Faça o pagamento e envie o comprovante.",
                ephemeral=True
            )
        except Exception as error:
            await interaction.response.send_message(
                f"Não consegui enviar o PIX: {error}", ephemeral=True
            )

    async def edit_callback(self, interaction):
        order = get_order(self.order_id)
        if not order or order["user_id"] != interaction.user.id:
            await interaction.response.send_message("Pedido não encontrado.", ephemeral=True)
            return
        await interaction.response.send_modal(QuantityModal(self.order_id))

    async def coupon_callback(self, interaction):
        order = get_order(self.order_id)
        if not order or order["user_id"] != interaction.user.id:
            await interaction.response.send_message("Pedido não encontrado.", ephemeral=True)
            return
        await interaction.response.send_modal(CouponModal(self.order_id))

    async def cancel_callback(self, interaction):
        with connect() as con:
            order = con.execute(
                "SELECT * FROM orders WHERE id = ?", (self.order_id,)
            ).fetchone()
            if not order or order["user_id"] != interaction.user.id:
                await interaction.response.send_message("Pedido não encontrado.", ephemeral=True)
                return
            if order["status"] != "PENDENTE":
                await interaction.response.send_message(
                    "Esse pedido já foi processado e não pode ser cancelado por aqui.",
                    ephemeral=True
                )
                return

            product = con.execute(
                "SELECT * FROM products WHERE id = ?", (order["product_id"],)
            ).fetchone()
            if product and product["stock"] != -1:
                con.execute(
                    "UPDATE products SET stock = stock + ? WHERE id = ?",
                    (order["quantity"], product["id"])
                )
            con.execute(
                "UPDATE orders SET status = 'CANCELADO' WHERE id = ?",
                (self.order_id,)
            )

        await interaction.response.send_message("Pedido cancelado.", ephemeral=True)
        try:
            await interaction.message.edit(view=None)
        except Exception:
            pass
        if order["thread_id"]:
            try:
                thread = await interaction.guild.fetch_channel(order["thread_id"])
                await thread.send("🗑️ Pedido cancelado pelo comprador.")
                await thread.edit(locked=True, archived=True)
            except Exception:
                pass


# ===========================
# BOTÕES DO PEDIDO
# ===========================

class OrderView(discord.ui.View):
    def __init__(self, order_id):
        super().__init__(timeout=None)
        self.order_id = order_id

        pay = discord.ui.Button(
            label="Ir para o Pagamento",
            emoji="💳",
            style=discord.ButtonStyle.success,
            custom_id=f"nexus:order:pay:{order_id}"
        )
        edit = discord.ui.Button(
            label="Editar Quantidade",
            emoji="✏️",
            style=discord.ButtonStyle.primary,
            custom_id=f"nexus:order:quantity:{order_id}"
        )
        coupon = discord.ui.Button(
            label="Usar Cupom",
            emoji="🏷️",
            style=discord.ButtonStyle.secondary,
            custom_id=f"nexus:order:coupon:{order_id}"
        )
        cancel = discord.ui.Button(
            label="Cancelar",
            emoji="🗑️",
            style=discord.ButtonStyle.danger,
            custom_id=f"nexus:order:cancel:{order_id}"
        )
        pay.callback = self.pay_callback
        edit.callback = self.edit_callback
        coupon.callback = self.coupon_callback
        cancel.callback = self.cancel_callback
        self.add_item(pay)
        self.add_item(edit)
        self.add_item(coupon)
        self.add_item(cancel)

    async def pay_callback(self, interaction):
        order = get_order(self.order_id)
        if not order or order["user_id"] != interaction.user.id:
            await interaction.response.send_message("Pedido não encontrado.", ephemeral=True)
            return
        if order["status"] != "PENDENTE":
            await interaction.response.send_message("Esse pedido já foi processado.", ephemeral=True)
            return
        if not order["thread_id"]:
            await interaction.response.send_message("Atendimento do pedido não encontrado.", ephemeral=True)
            return
        try:
            thread = await interaction.guild.fetch_channel(order["thread_id"])
            await send_pix(thread, order["total"])
            await interaction.response.send_message(
                "PIX enviado no atendimento. Faça o pagamento e envie o comprovante.",
                ephemeral=True
            )
        except Exception as error:
            await interaction.response.send_message(
                f"Não consegui enviar o PIX: {error}", ephemeral=True
            )

    async def edit_callback(self, interaction):
        order = get_order(self.order_id)
        if not order or order["user_id"] != interaction.user.id:
            await interaction.response.send_message("Pedido não encontrado.", ephemeral=True)
            return
        await interaction.response.send_modal(QuantityModal(self.order_id))

    async def coupon_callback(self, interaction):
        order = get_order(self.order_id)
        if not order or order["user_id"] != interaction.user.id:
            await interaction.response.send_message("Pedido não encontrado.", ephemeral=True)
            return
        await interaction.response.send_modal(CouponModal(self.order_id))

    async def cancel_callback(self, interaction):
        with connect() as con:
            order = con.execute(
                "SELECT * FROM orders WHERE id = ?", (self.order_id,)
            ).fetchone()
            if not order or order["user_id"] != interaction.user.id:
                await interaction.response.send_message("Pedido não encontrado.", ephemeral=True)
                return
            if order["status"] != "PENDENTE":
                await interaction.response.send_message(
                    "Esse pedido já foi processado e não pode ser cancelado por aqui.",
                    ephemeral=True
                )
                return

            product = con.execute(
                "SELECT * FROM products WHERE id = ?", (order["product_id"],)
            ).fetchone()
            if product and product["stock"] != -1:
                con.execute(
                    "UPDATE products SET stock = stock + ? WHERE id = ?",
                    (order["quantity"], product["id"])
                )
            con.execute(
                "UPDATE orders SET status = 'CANCELADO' WHERE id = ?",
                (self.order_id,)
            )

        await interaction.response.send_message("Pedido cancelado.", ephemeral=True)
        try:
            await interaction.message.edit(view=None)
        except Exception:
            pass
        if order["thread_id"]:
            try:
                thread = await interaction.guild.fetch_channel(order["thread_id"])
                await thread.send("🗑️ Pedido cancelado pelo comprador.")
                await thread.edit(locked=True, archived=True)
            except Exception:
                pass


# ============================================================
# SELEÇÃO DE PRODUTOS
# ============================================================

class ProductSelect(discord.ui.Select):
    def __init__(self, products):
        options = []
        for product in products[:25]:
            stock_text = "Ilimitado" if product["stock"] == -1 else f"Estoque: {product['stock']}"
            options.append(discord.SelectOption(
                label=product["name"][:100],
                description=f"{money(product['price'])} • {stock_text}"[:100],
                value=str(product["id"])
            ))
        super().__init__(
            placeholder="Selecione o produto que deseja comprar",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction):
        product_id = int(self.values[0])
        await interaction.response.defer(ephemeral=True)

        with connect() as con:
            product = con.execute(
                "SELECT * FROM products WHERE id = ? AND active = 1",
                (product_id,)
            ).fetchone()
            if not product:
                await interaction.followup.send("Produto não encontrado.", ephemeral=True)
                return
            if product["stock"] == 0:
                await interaction.followup.send("Produto sem estoque.", ephemeral=True)
                return
            if product["stock"] != -1:
                con.execute(
                    "UPDATE products SET stock = stock - 1 WHERE id = ?",
                    (product_id,)
                )
            cursor = con.execute("""
                INSERT INTO orders(
                    user_id, product_id, product, product_name, unit_price,
                    quantity, total, status, created_at
                ) VALUES(?, ?, ?, ?, ?, 1, ?, 'PENDENTE', ?)
            """, (
                interaction.user.id,
                product_id,
                product["name"],
                product["name"],
                product["price"],
                product["price"],
                datetime.now(timezone.utc).isoformat()
            ))
            order_id = cursor.lastrowid

        try:
            thread = await create_private_thread(
                interaction.guild,
                interaction.user,
                f"pedido-{order_id}-{interaction.user.name}",
                "support_channel"
            )
            with connect() as con:
                con.execute(
                    "UPDATE orders SET thread_id = ? WHERE id = ?",
                    (thread.id, order_id)
                )
            order = get_order(order_id)
            order_message = await thread.send(
                f"{interaction.user.mention} seu pedido foi criado!",
                embed=order_embed(order),
                view=OrderView(order_id)
            )
            with connect() as con:
                con.execute(
                    "UPDATE orders SET order_message_id = ? WHERE id = ?",
                    (order_message.id, order_id)
                )
            await interaction.followup.send(
                f"Pedido criado com sucesso: {thread.mention}",
                ephemeral=True
            )
        except Exception as error:
            with connect() as con:
                if product["stock"] != -1:
                    con.execute(
                        "UPDATE products SET stock = stock + 1 WHERE id = ?",
                        (product_id,)
                    )
                con.execute("DELETE FROM orders WHERE id = ?", (order_id,))
            await interaction.followup.send(
                f"Não consegui criar o pedido: {error}", ephemeral=True
            )


class ProductSelectView(discord.ui.View):
    def __init__(self, products):
        super().__init__(timeout=180)
        self.add_item(ProductSelect(products))


# ============================================================
# PAINEL DE VENDAS
# ============================================================

class StorePanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Comprar",
        emoji="🛒",
        style=discord.ButtonStyle.success,
        custom_id="nexus:store:buy"
    )
    async def buy(self, interaction, button):
        with connect() as con:
            products = con.execute(
                "SELECT * FROM products WHERE active = 1 ORDER BY name"
            ).fetchall()

        if not products:
            await interaction.response.send_message(
                "Ainda não há produtos disponíveis.", ephemeral=True
            )
            return

        await interaction.response.send_message(
            "Escolha o produto que deseja comprar:",
            view=ProductSelectView(products),
            ephemeral=True
        )


# ============================================================
# TICKETS
# ============================================================

TICKET_OPTIONS = [
    discord.SelectOption(
        label="Suporte",
        description="Preciso de suporte",
        emoji="🛠️",
        value="Suporte"
    ),
    discord.SelectOption(
        label="Receber produto",
        description="Ajuda com um produto ou pedido",
        emoji="📦",
        value="Receber produto"
    ),
    discord.SelectOption(
        label="Parcerias",
        description="Abra seu ticket para parcerias",
        emoji="🤝",
        value="Parcerias"
    ),
]


class TicketCategorySelect(discord.ui.Select):
    def __init__(self):
        super().__init__(
            placeholder="➡️ Clique aqui para ver as opções",
            min_values=1,
            max_values=1,
            options=TICKET_OPTIONS
        )

    async def callback(self, interaction):
        category = self.values[0]
        await interaction.response.defer(ephemeral=True)
        try:
            thread = await create_private_thread(
                interaction.guild,
                interaction.user,
                f"{category}-{interaction.user.name}",
                "ticket_channel"
            )
            admin_role = setting("admin_role")
            role_text = f"<@&{admin_role}>" if admin_role else "Equipe"

            embed = discord.Embed(
                title=f"🎫 {category}",
                description=(
                    f"Olá {interaction.user.mention}!\n\n"
                    "Seu atendimento foi criado com sucesso. "
                    "Explique sua solicitação e aguarde um membro da equipe.\n\n"
                    f"{role_text}, há um novo ticket aguardando atendimento."
                ),
                color=discord.Color.blurple()
            )
            banner = setting("ticket_welcome_banner")
            if banner:
                embed.set_image(url=banner)
            embed.set_footer(text="Nexus Store • Atendimento privado")

            await thread.send(
                content=role_text,
                embed=embed,
                view=TicketControlsView()
            )
            await interaction.followup.send(
                f"Seu ticket foi criado: {thread.mention}",
                ephemeral=True
            )
        except Exception as error:
            await interaction.followup.send(
                f"Não consegui abrir o ticket: {error}", ephemeral=True
            )


class TicketMenuView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketCategorySelect())


class TicketControlsView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Notificar",
        emoji="🔔",
        style=discord.ButtonStyle.primary,
        custom_id="nexus:ticket:notify"
    )
    async def notify(self, interaction, button):
        if not is_admin(interaction.user):
            await interaction.response.send_message(
                "Somente a equipe pode notificar.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            "🔔 A equipe foi notificada neste ticket."
        )

    @discord.ui.button(
        label="Assumir Ticket",
        emoji="🎟️",
        style=discord.ButtonStyle.secondary,
        custom_id="nexus:ticket:claim"
    )
    async def claim(self, interaction, button):
        if not is_admin(interaction.user):
            await interaction.response.send_message(
                "Somente a equipe pode assumir tickets.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"👤 Ticket assumido por {interaction.user.mention}."
        )

    @discord.ui.button(
        label="Deletar e Salvar",
        emoji="🗑️",
        style=discord.ButtonStyle.danger,
        custom_id="nexus:ticket:close"
    )
    async def close(self, interaction, button):
        if not is_admin(interaction.user):
            await interaction.response.send_message(
                "Somente a equipe pode fechar tickets.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            "🔒 Ticket fechado e arquivado. O histórico permanece salvo no Discord."
        )
        try:
            await interaction.channel.edit(locked=True, archived=True)
        except Exception as error:
            print("Erro ao arquivar ticket:", repr(error))


# ============================================================
# EVENTOS E TRATAMENTO DE ERROS
# ============================================================

@bot.event
async def on_ready():
    initialize()
    bot.add_view(StorePanelView())
    bot.add_view(TicketMenuView())
    bot.add_view(TicketControlsView())

    # Reativa os botões de pedidos pendentes após reiniciar o bot.
    with connect() as con:
        pending = con.execute(
            "SELECT id FROM orders WHERE status = 'PENDENTE'"
        ).fetchall()
    for row in pending:
        bot.add_view(OrderView(row["id"]))

    try:
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
        else:
            await bot.tree.sync()
        print("Comandos sincronizados!")
    except Exception as error:
        print("Erro ao sincronizar comandos:", repr(error))

    print(f"Nexus Store online: {bot.user}")


@bot.tree.error
async def on_app_command_error(interaction, error):
    original = getattr(error, "original", error)
    if isinstance(error, app_commands.CheckFailure):
        message = str(error) or "Você não tem permissão para usar este comando."
    else:
        print("Erro em comando:", repr(original))
        message = "Ocorreu um erro. Confira as permissões e os logs do Railway."

    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except Exception:
        pass


# ============================================================
# CONFIGURAÇÕES
# ============================================================

@bot.tree.command(name="configurar_canais", description="Configurar canais e cargo da equipe")
@admin_check()
async def configurar_canais(
    interaction: discord.Interaction,
    canal_vendas: discord.TextChannel,
    canal_tickets: discord.TextChannel,
    cargo_equipe: discord.Role
):
    save_setting("support_channel", canal_vendas.id)
    save_setting("ticket_channel", canal_tickets.id)
    save_setting("admin_role", cargo_equipe.id)
    await interaction.response.send_message(
        "✅ Configurações salvas!\n"
        f"Canal de pedidos: {canal_vendas.mention}\n"
        f"Canal de tickets: {canal_tickets.mention}\n"
        f"Cargo da equipe: {cargo_equipe.mention}",
        ephemeral=True
    )


@bot.tree.command(name="configurar_pix", description="Cadastrar chave PIX da loja")
@admin_check()
async def configurar_pix(
    interaction: discord.Interaction,
    chave: str,
    titular: str,
    cidade: str = "ARACAJU"
):
    if not 1 <= len(chave.strip()) <= 100:
        await interaction.response.send_message("Chave PIX inválida.", ephemeral=True)
        return
    if not 1 <= len(titular.strip()) <= 25:
        await interaction.response.send_message(
            "O titular deve ter entre 1 e 25 caracteres.", ephemeral=True
        )
        return
    if not 1 <= len(cidade.strip()) <= 15:
        await interaction.response.send_message(
            "A cidade deve ter entre 1 e 15 caracteres.", ephemeral=True
        )
        return

    save_setting("pix_key", chave.strip())
    save_setting("pix_holder", titular.strip())
    save_setting("pix_city", cidade.strip().upper())
    await interaction.response.send_message(
        "✅ PIX cadastrado. O bot enviará somente o código copia e cola, sem QR Code.",
        ephemeral=True
    )


@bot.tree.command(name="ver_pix", description="Consultar PIX cadastrado")
@admin_check()
async def ver_pix(interaction):
    key = setting("pix_key")
    holder = setting("pix_holder")
    if not key:
        await interaction.response.send_message(
            "Nenhuma chave PIX cadastrada.", ephemeral=True
        )
        return
    await interaction.response.send_message(
        f"**Chave:** `{key}`\n**Titular:** {holder}",
        ephemeral=True
    )


@bot.tree.command(name="remover_pix", description="Remover chave PIX")
@admin_check()
async def remover_pix(interaction):
    with connect() as con:
        con.execute("""
            DELETE FROM settings
            WHERE key IN ('pix_key', 'pix_holder', 'pix_city')
        """)
    await interaction.response.send_message("PIX removido.", ephemeral=True)


# ============================================================
# PRODUTOS E ESTOQUE
# ============================================================

@bot.tree.command(name="produto", description="Cadastrar ou atualizar produto")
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
            "Estoque inválido. Use -1 para ilimitado.", ephemeral=True
        )
        return
        
    return
    try:
        cents = parse_price(preco)
    except (ValueError, InvalidOperation) as error:
        await interaction.response.send_message(
            str(error),
            ephemeral=True
        )
        return

    with connect() as con:
        con.execute("""
            INSERT INTO products(name, price, description, stock, active)
            VALUES(?, ?, ?, ?, 1)
            ON CONFLICT(name) DO UPDATE SET
                price = excluded.price,
                description = excluded.description,
                stock = excluded.stock,
                active = 1
        """, (nome.strip(), cents, descricao[:1000], estoque))

    await interaction.response.send_message(
        f"✅ Produto **{nome}** salvo!\nPreço: {money(cents)}",
        ephemeral=True
    )


@bot.tree.command(
    name="listar_paineis",
    description="Lista todos os paineis"
)
async def listar_paineis(interaction: discord.Interaction):
    await interaction.response.send_message(
        "Comando executado com sucesso!",
        ephemeral=True
    )
