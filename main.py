import discord
from discord.ext import commands
from discord import app_commands
import os
import json

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents)

ARQ = "config.json"

def carregar():
    try:
        with open(ARQ, "r") as f:
            return json.load(f)
    except:
        return {
            "cargo": None,
            "categoria": None,
            "produtos": [],
            "pix": None,
            "banner": None,
            "descricao_loja": "Selecione o produto no menu abaixo para ver como comprar.",
            "tickets": [
                {"nome": "Receber produto", "emoji": "🟢", "descricao": "Ja comprei e quero receber"},
                {"nome": "Problemas", "emoji": "⚠️", "descricao": "Problema com produto / entrega"},
                {"nome": "Reembolso", "emoji": "🤲", "descricao": "Solicitar reembolso"},
                {"nome": "Suporte", "emoji": "👤", "descricao": "Duvida geral / suporte"}
            ]
        }

def salvar():
    with open(ARQ, "w") as f:
        json.dump(config, f, indent=4)

config = carregar()

# ===== TICKET =====
class TicketSelect(discord.ui.Select):
    def __init__(self):
        options = []
        for t in config.get("tickets", []):
            options.append(
                discord.SelectOption(
                    label=t["nome"][:100],
                    description=t.get("descricao", "")[:100],
                    emoji=t.get("emoji", "🎫")
                )
            )
        super().__init__(
            placeholder="Selecione o ticket que deseja abrir",
            options=options,
            custom_id="ticket_select"
        )

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        if not config["categoria"]:
            await interaction.response.send_message(
                "O dono ainda nao configurou. Use /config categoria",
                ephemeral=True
            )
            return
        categoria = guild.get_channel(config["categoria"])
        cargo = None
        if config["cargo"]:
            cargo = guild.get_role(config["cargo"])
        for ch in guild.text_channels:
            if ch.name == f"ticket-{interaction.user.name.lower()}":
                await interaction.response.send_message(
                    f"Voce ja tem ticket: {ch.mention}",
                    ephemeral=True
                )
                return
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
        }
        if cargo:
            overwrites[cargo] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        canal = await guild.create_text_channel(
            name=f"ticket-{interaction.user.name}",
            category=categoria,
            overwrites=overwrites
        )
        embed = discord.Embed(
            title=f"Ticket - {self.values[0]}",
            description=f"Ola {interaction.user.mention}\nCategoria: {self.values[0]}\n\nDescreva aqui que a equipe vai te atender.",
            color=0x2b2d31
        )
        texto = interaction.user.mention
        if cargo:
            texto = texto + " " + cargo.mention
        await canal.send(content=texto, embed=embed, view=FecharView())
        await interaction.response.send_message(
            f"Ticket criado: {canal.mention}",
            ephemeral=True
        )

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if config.get("tickets"):
            self.add_item(TicketSelect())

class FecharView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Fechar Ticket", style=discord.ButtonStyle.red, custom_id="fechar")
    async def fechar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Fechando em 3s...")
        await interaction.channel.delete()

# ===== VENDAS =====
class VendasSelect(discord.ui.Select):
    def __init__(self):
        options = []
        for p in config["produtos"]:
            options.append(
                discord.SelectOption(
                    label=p["nome"][:100],
                    description=f"R$ {p['preco']} - {p.get('descricao', '')[:50]}",
                    emoji="🛒"
                )
            )
        super().__init__(
            placeholder="Selecione o produto que deseja comprar",
            options=options,
            custom_id="vendas_select"
        )

    async def callback(self, interaction: discord.Interaction):
        prod = None
        for p in config["produtos"]:
            if p["nome"][:100] == self.values[0]:
                prod = p
        pix = config.get("pix") or "PIX nao configurado ainda"
        await interaction.response.send_message(
            f"Voce escolheu {prod['nome']} - R$ {prod['preco']}\n{prod.get('descricao', '')}\n\nPIX (so voce ve): `{pix}`\n\n1. Faca o PIX\n2. Abra um ticket em Receber produto\n3. Mande o comprovante",
            ephemeral=True
        )

class VendasView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if config["produtos"]:
            self.add_item(VendasSelect())

def fazer_embed_loja():
    embed = discord.Embed(
        title="Loja",
        description=config.get("descricao_loja", ""),
        color=0x00ff88
    )
    for p in config["produtos"]:
        embed.add_field(
            name=f"{p['nome']}",
            value=f"Preco: R$ {p['preco']}\n{p.get('descricao', '')}",
            inline=False
        )
    if config.get("banner"):
        embed.set_image(url=config["banner"])
    return embed

# ===== GRUPOS / =====
painel = app_commands.Group(name="painel", description="Criar paineis")
config_group = app_commands.Group(name="config", description="Configurar o bot")
produto = app_commands.Group(name="produto", description="Gerenciar produtos")
embed_group = app_commands.Group(name="embed", description="Criar embeds personalizados")
ticket_group = app_commands.Group(name="ticket", description="Gerenciar tipos de ticket")
bot.tree.add_command(painel)
bot.tree.add_command(config_group)
bot.tree.add_command(produto)
bot.tree.add_command(embed_group)
bot.tree.add_command