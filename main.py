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
bot.tree.add_command(ticket_group)

@painel.command(name="ticket", description="Criar painel de ticket")
@app_commands.checks.has_permissions(administrator=True)
async def painel_ticket(interaction: discord.Interaction):
    if not config.get("tickets"):
        await interaction.response.send_message(
            "Adicione um tipo de ticket primeiro: /ticket adicionar",
            ephemeral=True
        )
        return
    embed = discord.Embed(
        title="Central de Atendimento",
        description="Selecione a categoria de atendimento no menu abaixo.",
        color=0x2b2d31
    )
    await interaction.response.send_message(embed=embed, view=TicketView())

@painel.command(name="vendas", description="Criar painel de vendas")
@app_commands.checks.has_permissions(administrator=True)
async def painel_vendas(interaction: discord.Interaction):
    if not config["produtos"]:
        await interaction.response.send_message(
            "Adicione um produto primeiro: /produto adicionar",
            ephemeral=True
        )
        return
    await interaction.response.send_message(embed=fazer_embed_loja(), view=VendasView())

@config_group.command(name="cargo", description="Definir cargo que atende ticket")
@app_commands.checks.has_permissions(administrator=True)
async def config_cargo(interaction: discord.Interaction, cargo: discord.Role):
    config["cargo"] = cargo.id
    salvar()
    await interaction.response.send_message(
        f"Cargo de suporte: {cargo.mention}",
        ephemeral=True
    )

@config_group.command(name="categoria", description="Definir onde os tickets sao criados")
@app_commands.checks.has_permissions(administrator=True)
async def config_categoria(interaction: discord.Interaction, categoria: discord.CategoryChannel):
    config["categoria"] = categoria.id
    salvar()
    await interaction.response.send_message(
        f"Tickets em: {categoria.name}",
        ephemeral=True
    )

@config_group.command(name="pix", description="Definir o PIX da loja (unico, fica escondido)")
@app_commands.checks.has_permissions(administrator=True)
async def config_pix(interaction: discord.Interaction, chave: str):
    config["pix"] = chave
    salvar()
    await interaction.response.send_message(
        "PIX da loja salvo! Ele so vai aparecer pra quem clicar em comprar.",
        ephemeral=True
    )

@config_group.command(name="banner", description="Colocar banner/imagem no painel de vendas")
@app_commands.checks.has_permissions(administrator=True)
async def config_banner(interaction: discord.Interaction, link_da_imagem: str):
    config["banner"] = link_da_imagem
    salvar()
    await interaction.response.send_message(
        "Banner salvo! Usa /painel vendas de novo pra atualizar.",
        ephemeral=True
    )

@config_group.command(name="descricao", description="Mudar a descricao do painel de vendas")
@app_commands.checks.has_permissions(administrator=True)
async def config_descricao(interaction: discord.Interaction, texto: str):
    config["descricao_loja"] = texto
    salvar()
    await interaction.response.send_message("Descricao atualizada!", ephemeral=True)

@ticket_group.command(name="adicionar", description="Adicionar um tipo de ticket")
@app_commands.checks.has_permissions(administrator=True)
async def ticket_add(interaction: discord.Interaction, nome: str, descricao: str, emoji: str = "🎫"):
    config["tickets"].append({"nome": nome, "descricao": descricao, "emoji": emoji})
    salvar()
    await interaction.response.send_message(
        f"Ticket adicionado: {emoji} {nome}\nDepois usa /painel ticket de novo pra atualizar.",
        ephemeral=True
    )

@ticket_group.command(name="remover", description="Remover um tipo de ticket")
@app_commands.checks.has_permissions(administrator=True)
async def ticket_remover(interaction: discord.Interaction, nome: str):
    antes = len(config["tickets"])
    nova_lista = []
    for t in config["tickets"]:
        if t["nome"].lower() != nome.lower():
            nova_lista.append(t)
    config["tickets"] = nova_lista
    salvar()
    if len(config["tickets"]) < antes:
        await interaction.response.send_message("Removido! Usa /painel ticket de novo.", ephemeral=True)
    else:
        await interaction.response.send_message("Nao achei.", ephemeral=True)

@ticket_group.command(name="lista", description="Ver todos os tipos de ticket")
async def ticket_lista(interaction: discord.Interaction):
    if not config.get("tickets"):
        await interaction.response.send_message("Nenhum tipo de ticket.", ephemeral=True)
        return
    txt = ""
    for t in config["tickets"]:
        txt = txt + f"{t.get('emoji', '🎫')} {t['nome']} - {t.get('descricao', '')}\n"
    await interaction.response.send_message(f"Tipos de ticket:\n{txt}", ephemeral=True)

@ticket_group.command(name="limpar", description="Apagar todos os tipos de ticket pra comecar do zero")
@app_commands.checks.has_permissions(administrator=True)
async def ticket_limpar(interaction: discord.Interaction):
    config["tickets"] = []
    salvar()
    await interaction.response.send_message(
        "Todos os tickets apagados! Agora adiciona os seus com /ticket adicionar",
        ephemeral=True
    )

@produto.command(name="adicionar", description="Adicionar um produto")
@app_commands.checks.has_permissions(administrator=True)
async def produto_add(interaction: discord.Interaction, nome: str, preco: str, descricao: str = ""):
    config["produtos"].append({"nome": nome, "preco": preco, "descricao": descricao})
    salvar()
    await interaction.response.send_message(
        f"Adicionado: {nome} - R$ {preco}",
        ephemeral=True
    )

@produto.command(name="editar", description="Editar preco, nome ou descricao")
@app_commands.checks.has_permissions(administrator=True)
async def produto_editar(interaction: discord.Interaction, nome: str, novo_preco: str = None, novo_nome: str = None, nova_descricao: str = None):
    prod = None
    for p in config["produtos"]:
        if p["nome"].lower() == nome.lower():
            prod = p
    if not prod:
        await interaction.response.send_message("Produto nao achado.", ephemeral=True)
        return
    if novo_preco:
        prod["preco"] = novo_preco
    if novo_nome:
        prod["nome"] = novo_nome
    if nova_descricao is not None:
        prod["descricao"] = nova_descricao
    salvar()
    await interaction.response.send_message(
        f"Atualizado: {prod['nome']} - R$ {prod['preco']}",
        ephemeral=True
    )

@produto.command(name="remover", description="Remover um produto")
@app_commands.checks.has_permissions(administrator=True)
async def produto_remover(interaction: discord.Interaction, nome: str):
    antes = len(config["produtos"])
    nova_lista = []
    for p in config["produtos"]:
        if p["nome"].lower() != nome.lower():
            nova_lista.append(p)
    config["produtos"] = nova_lista
    salvar()
    if len(config["produtos