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
    except: return {"cargo": None, "categoria": None, "produtos": []}
def salvar():
    with open(ARQ, "w") as f: json.dump(config, f, indent=4)
config = carregar()

# ===== TICKET =====
class TicketSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Receber produto", emoji="🟢", description="Já comprei e quero receber"),
            discord.SelectOption(label="Problemas", emoji="⚠️", description="Problema com produto / entrega"),
            discord.SelectOption(label="Reembolso", emoji="🤲", description="Solicitar reembolso"),
            discord.SelectOption(label="Suporte", emoji="👤", description="Dúvida geral / suporte"),
        ]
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
        super().__init__(timeout=None); self.add_item(TicketSelect())

class FecharView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="🔒 Fechar Ticket", style=discord.ButtonStyle.red, custom_id="fechar")
    async def fechar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Fechando em 3s...")
        await interaction.channel.delete()

# ===== VENDAS =====
class VendasSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=p["nome"][:100], description=f"R$ {p['preco']} - Clique para comprar", emoji="🛒") for p in config["produtos"]]
        super().__init__(placeholder="Selecione o produto que deseja comprar", options=options, custom_id="vendas_select")
    async def callback(self, interaction: discord.Interaction):
        prod = next((p for p in config["produtos"] if p["nome"][:100] == self.values[0]), None)
        await interaction.response.send_message(f"Você escolheu **{prod['nome']}** - **R$ {prod['preco']}**\n**PIX:** `{prod['pix']}`\n\n1. Faça o PIX\n2. Abra um ticket em **Receber produto**\n3. Mande o comprovante", ephemeral=True)

class VendasView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if config["produtos"]: self.add_item(VendasSelect())

# ===== GRUPOS / =====
painel = app_commands.Group(name="painel", description="Criar painéis")
config_group = app_commands.Group(name="config", description="Configurar o bot")
produto = app_commands.Group(name="produto", description="Gerenciar produtos")
bot.tree.add_command(painel)
bot.tree.add_command(config_group)
bot.tree.add_command(produto)

@painel.command(name="ticket", description="Criar painel de ticket")
@app_commands.checks.has_permissions(administrator=True)
async def painel_ticket(interaction: discord.Interaction):
    embed = discord.Embed(title="Central de Atendimento", description="Selecione a categoria de atendimento no menu abaixo.", color=0x2b2d31)
    embed.set_footer(text="Tickets")
    await interaction.response.send_message(embed=embed, view=TicketView())

@painel.command(name="vendas", description="Criar painel de vendas")
@app_commands.checks.has_permissions(administrator=True)
async def painel_vendas(interaction: discord.Interaction):
    if not config["produtos"]:
        await interaction.response.send_message("Adicione um produto primeiro: `/produto adicionar`", ephemeral=True); return
    embed = discord.Embed(title="🛒 Loja", description="Selecione o produto no menu abaixo para ver o PIX e comprar.", color=0x00ff88)
    for p in config["produtos"]:
        embed.add_field(name=f"📦 {p['nome']}", value=f"**Preço:** R$ {p['preco']}\n**PIX:** `{p['pix']}`", inline=False)
    await interaction.response.send_message(embed=embed, view=VendasView())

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

@produto.command(name="adicionar", description="Adicionar um produto")
@app_commands.checks.has_permissions(administrator=True)
async def produto_add(interaction: discord.Interaction, nome: str, preco: str, pix: str):
    config["produtos"].append({"nome": nome, "preco": preco, "pix": pix}); salvar()
    await interaction.response.send_message(f"✅ Adicionado: **{nome}** - R$ {preco}", ephemeral=True)

@produto.command(name="editar", description="Editar preço, PIX ou nome de um produto")
@app_commands.checks.has_permissions(administrator=True)
async def produto_editar(interaction: discord.Interaction, nome: str, novo_preco: str = None, novo_pix: str = None, novo_nome: str = None):
    prod = next((p for p in config["produtos"] if p["nome"].lower() == nome.lower()), None)
    if not prod:
        await interaction.response.send_message("❌ Produto não achado. Usa `/produto lista` pra ver o nome certinho.", ephemeral=True); return
    if novo_preco: prod["preco"] = novo_preco
    if novo_pix: prod["pix"] = novo_pix
    if novo_nome: prod["nome"] = novo_nome
    salvar()
    await interaction.response.send_message(f"✅ Atualizado!\n**Produto:** {prod['nome']}\n**Preço:** R$ {prod['preco']}\n**PIX:** `{prod['pix']}`", ephemeral=True)

@produto.command(name="remover", description="Remover um produto")
@app_commands.checks.has_permissions(administrator=True)
async def produto_remover(interaction: discord.Interaction, nome: str):
    antes = len(config["produtos"])
    config["produtos"] = [p for p in config["produtos"] if p["nome"].lower() != nome.lower()]
    salvar()
    await interaction.response.send_message("✅ Removido!" if len(config["produtos"]) < antes else "❌ Não achei.", ephemeral=True)

@produto.command(name="lista", description="Ver todos os produtos")
async def produto_lista(interaction: discord.Interaction):
    if not config["produtos"]:
        await interaction.response.send_message("Nenhum produto.", ephemeral=True); return
    txt = "\n".join([f"• **{p['nome']}** - R$ {p['preco']} - PIX: `{p['pix']}`" for p in config["produtos"]])
    await interaction.response.send_message(f"📦 **Produtos:**\n{txt}", ephemeral=True)

@bot.event
async def on_ready():
    bot.add_view(TicketView()); bot.add_view(VendasView()); bot.add_view(FecharView())
    await bot.tree.sync()
    print(f"Online como {bot.user} - comandos / sincronizados!")

bot.run(os.getenv("TOKEN"))