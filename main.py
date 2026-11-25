import discord
from discord.ext import commands
import os

# --- CONFIGURAÇÃO - EDITA AQUI ---
CHAVE_PIX = "17c3e9eb-b129-46ec-8468-a157e142a205"
NOME_PIX = "ADRYAN VINÍCIUS SANTOS DA LUZ "
CARGO_STAFF_ID = 0  # coloca o ID do cargo staff depois
# ---------------------------------

# Lê o TOKEN do arquivo 'env' sem ponto
TOKEN = ""
try:
    with open("env", "r") as f:
        for linha in f:
            if "TOKEN=" in linha:
                TOKEN = linha.strip().replace("TOKEN=", "").strip()
except:
    TOKEN = os.getenv("TOKEN", "")

intents = discord.Intents.all()
bot = commands.Bot(command_prefix=".", intents=intents)

# --- PAINEL DE TICKET ---
class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🛒 Comprar",
style=discord.ButtonStyle.green, custom_id="comprar")
    async def comprar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await abrir_ticket(interaction, "compra", "🛒 Compra")

    @discord.ui.button(label="💸 Enviar Comprovante", style=discord.ButtonStyle.blurple, custom_id="comprovante")
    async def comprovante(self, interaction: discord.Interaction, button: discord.ui.Button):
        await abrir_ticket(interaction, "comprovante", "💸 Comprovante")

    @discord.ui.button(label="🛠️ Suporte",
style=discord.ButtonStyle.gray, custom_id="suporte")
    async def suporte(self, interaction: discord.Interaction, button: discord.ui.Button):
        await abrir_ticket(interaction, "suporte", "🛠️ Suporte")

async def abrir_ticket(interaction, tipo, nome):
    guild = interaction.guild
    # Cria canal de ticket
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),
        interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
        guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
    }
    canal = await guild.create_text_channel(f"ticket-{interaction.user.name}", overwrites=overwrites)
    await interaction.response.send_message(f"Ticket criado: {canal.mention}", ephemeral=True)
    await canal.send(f"Olá {interaction.user.mention}! Você abriu um ticket de **{nome}**.\nMande sua dúvida ou comprovante aqui que um staff vai te atender.\n\nPara fechar, clique no botão abaixo.", view=FecharView())

class FecharView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="🔒 Fechar Ticket", style=discord.ButtonStyle.red)
    async def fechar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Fechando ticket em 3 segundos...")
        await interaction.channel.delete()

# --- COMANDO .ps ---
@bot.command(name="ps")
async def ps(ctx):
    await ctx.message.delete()
    embed = discord.Embed(title="📩 Precisa de ajuda?", description="Clique em um botão abaixo para abrir seu ticket!", color=0x2b2d31)
    await ctx.send(embed=embed, view=TicketView())

# --- LOJA COM PIX MANUAL ---
@bot.command(name="loja")
async def loja(ctx):
    embed = discord.Embed(title="🛒 LOJA", description=f"**VIP 30 Dias - R$ 19,90**\n\nClique em Comprar para gerar seu Pix Manual", color=0x00ff00)
    await ctx.send(embed=embed, view=LojaView())

class LojaView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="🛒 Comprar VIP - R$ 19,90", style=discord.ButtonStyle.green)
    async def comprar_vip(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(title="💸 Pagamento via Pix Manual", description=f"**Produto:** VIP 30 Dias\n**Valor:** R$ 19,90\n\n**Chave Pix:** `{CHAVE_PIX}`\n**Nome:** {NOME_PIX}\n\n1. Copie a chave e pague no seu banco\n2. Clique em JÁ PAGUEI e mande o comprovante", color=0x00ff00)
        await interaction.response.send_message(embed=embed, view=JaPagueiView(), ephemeral=True)

class JaPagueiView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="✅ Já Paguei", style=discord.ButtonStyle.green)
    async def ja_paguei(self, interaction: discord.Interaction, button: discord.ui.Button):
        await abrir_ticket(interaction, "comprovante", "💸 Comprovante")
        await interaction.followup.send("Ticket aberto! Manda o comprovante lá.", ephemeral=True)

@bot.event
async def on_ready():
    print(f"Bot online como {bot.user}")
    bot.add_view(TicketView())
    bot.add_view(FecharView())
    bot.add_view(LojaView())
    bot.add_view(JaPagueiView())

bot.run(TOKEN)