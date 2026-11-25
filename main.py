import discord
from discord.ext import commands
from discord import app_commands
import os, json

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents)

ARQ = "config.json"
def carregar():
    try:
        with open(ARQ, "r") as f: return json.load(f)
    except: return {"cargo": None, "categoria": None, "produtos": [], "pix": None, "banner": None, "descricao_loja": "Selecione o produto no menu abaixo para ver como comprar.", "tickets": [{"nome":"Receber produto","emoji":"🟢","descricao":"Já comprei e quero receber"},{"nome":"Problemas","emoji":"⚠️","descricao":"Problema com produto / entrega"},{"nome":"Reembolso","emoji":"🤲","descricao":"Solicitar reembolso"},{"nome":"Suporte","emoji":"👤","descricao":"Dúvida geral / suporte"}]}
def salvar():
    with open(ARQ, "w") as f: json.dump(config, f, indent=4)
config = carregar()

# ===== TICKET - AGORA CONFIGURÁVEL =====
class TicketSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=t["nome"][:100], description=t.get("descricao","")[:100], emoji=t.get("emoji","🎫")) for t in config.get("tickets",[])]
        super().__init__(placeholder="Selecione o ticket que deseja abrir", options=options, custom_id="ticket_select")
    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        if not config["categoria"]:
            await interaction.response.send_message("⚠️ O dono ainda não configurou. Use `/config categoria`", ephemeral=True); return
        categoria = guild.get_channel(config["categoria"])
        cargo = guild.get_role(config["cargo"]) if config["cargo"] else None
        for ch in guild.text_channels:
            if ch.name == f"ticket-{interaction.user.name.lower()}":
                await interaction.response.send_message(f"Você já tem ticket: {ch.mention}", ephemeral=True); return
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
        }
        if cargo: overwrites[cargo] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        canal = await guild.create_text_channel(name=f"ticket-{interaction.user.name}", category=categoria, overwrites=overwrites)
        embed = discord.Embed(title=f"🎫 Ticket - {self.values[0]}", description=f"Olá {interaction.user.mention}\n**Categoria:** {self.values[0]}\n\nDescreva aqui que a equipe vai te atender.", color=0x2b2d31)
        await canal.send(content=f"{interaction.user.mention} {cargo.mention if cargo else ''}", embed=embed, view=FecharView())
        await interaction.response.send_message(f"Ticket criado: {canal.mention}", ephemeral=True)

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if config.get("tickets"): self.add_item(TicketSelect())

class FecharView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="🔒 Fechar Ticket", style=discord.ButtonStyle.red, custom_id="fechar")
    async def fechar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Fechando em 3s...")
        await interaction.channel.delete()

# ===== VENDAS =====
class VendasSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=p["nome"][:100], description=f"R$ {p['preco']} - {p.get('descricao','')[:50]}", emoji="🛒") for p in config["produtos"]]
        super().__init__(placeholder="Selecione o produto que deseja comprar", options=options, custom_id="vendas_select")
    async def callback(self, interaction: discord.Interaction):
        prod = next((p for p in config["produtos"] if p["nome"][:100] == self.values[0]), None)
        pix = config.get("pix") or "PIX não configurado ainda"
        await interaction.response.send_message(f"Você escolheu **{prod['nome']}** - **R$ {prod['preco']}**\n{prod.get('descricao','')}\n\n**PIX (só você vê):** `{pix}`\n\n1. Faça o PIX\n2. Abra um ticket em **Receber produto**\n3. Mande o comprovante", ephemeral=True)

class VendasView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if config["produtos"]: self.add_item(VendasSelect())

def fazer_embed_loja():
    embed = discord.Embed(title="🛒 Loja", description=config.get("descricao_loja",""), color=0x00ff88)
    for p in config["produtos"]:
        embed.add_field(name=f"📦 {p['nome']}", value=f"**Preço:** R$ {p['preco']}\n{p.get('descricao','')}", inline=False)
    if config.get("banner"): embed.set_image(url=config["banner"])
    return embed

# ===== GRUPOS / =====
painel = app_commands.Group(name="painel", description="Criar painéis")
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
        await interaction.response.send_message("Adicione um tipo de ticket primeiro: `/ticket adicionar`", ephemeral=True); return
    embed = discord.Embed(title="Central de Atendimento", description="Selecione a categoria de atendimento no menu abaixo.", color=0x2b2d31)
    embed.set_footer(text="Tickets")
    await interaction.response.send_message(embed=embed, view=TicketView())

@painel.command(name="vendas", description="Criar painel de vendas")
@app_commands.checks.has_permissions(administrator=True)
async def painel_vendas(interaction: discord.Interaction):
    if not config["produtos"]:
        await interaction.response.send_message("Adicione um produto primeiro: `/produto adicionar`", ephemeral=True); return
    await interaction.response.send_message(embed=fazer_embed_loja(), view=VendasView())

@config_group.command(name="cargo", description="Definir cargo que atende ticket")
@app_commands.checks.has_permissions(administrator=True)
async def config_cargo(interaction: discord.Interaction, cargo: discord.Role):
    config["cargo"] = cargo.id; salvar()
    await interaction.response.send_message(f"✅ Cargo de suporte: {cargo.mention}", ephemeral=True)

@config_group.command(name="categoria", description="Definir onde os tickets são criados")
@app_commands.checks.has_permissions(administrator=True)
async def config_categoria(interaction: discord.Interaction, categoria: discord.CategoryChannel):
    config["categoria"] = categoria.id; salvar()
    await interaction.response.send_message(f"✅ Tickets em: **{categoria.name}**", ephemeral=True)

@config_group.command(name="pix", description="Definir o PIX da loja (único, fica escondido)")
@app_commands.checks.has_permissions(administrator=True)
async def config_pix(interaction: discord.Interaction, chave: str):
    config["pix"] = chave; salvar()
    await interaction.response.send_message(f"✅ PIX da loja salvo! Ele só vai aparecer pra quem clicar em comprar.", ephemeral=True)

@config_group.command(name="banner", description="Colocar banner/imagem no painel de vendas")
@app_commands.checks.has_permissions(administrator=True)
async def config_banner(interaction: discord.Interaction, link_da_imagem: str):
    config["banner"] = link_da_imagem; salvar()
    await interaction.response.send_message(f"✅ Banner salvo! Usa `/painel vendas` de novo pra atualizar.", ephemeral=True)

@config_group.command(name="descricao", description="Mudar a descrição do painel de vendas")
@app_commands.checks.has_permissions(administrator=True)
async def config_descricao(interaction: discord.Interaction, texto: str):
    config["descricao_loja"] = texto; salvar()
    await interaction.response.send_message(f"✅ Descrição atualizada!", ephemeral=True)

# ===== TICKETS CONFIGURÁVEIS =====
@ticket_group.command(name="adicionar", description="Adicionar um tipo de ticket")
@app_commands.checks.has_permissions(administrator=True)
async def ticket_add(interaction: discord.Interaction, nome: str, descricao: str, emoji: str = "🎫"):