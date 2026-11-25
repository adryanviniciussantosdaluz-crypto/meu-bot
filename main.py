import discord
from discord.ext import commands
import os
import asyncio

# ============ TOKEN - já pega do Render sozinho ============
TOKEN = os.getenv("TOKEN")
if not TOKEN:
    try:
        with open("env", "r", encoding="utf-8") as f:
            for line in f:
                if "TOKEN=" in line:
                    TOKEN = line.strip().split("TOKEN=", 1)[1].strip().strip('"').strip("'")
                    break
    except:
        pass

# ============ PIX - você configura com .setpix, sem mexer aqui ============
CHAVE_PIX = os.getenv("CHAVE_PIX", "não configurada")
NOME_PIX = os.getenv("NOME_PIX", "Configure com .setpix")

try:
    with open("pix.txt", "r", encoding="utf-8") as f:
        salvo = f.read().strip()
        if salvo:
            CHAVE_PIX = salvo
except:
    pass

intents = discord.Intents.all()
bot = commands.Bot(command_prefix=".", intents=intents)

# Função pra saber se é dono sem precisar colocar ID
async def e_dono(ctx):
    try:
        return await bot.is_owner(ctx.author)
    except:
        return ctx.author == ctx.guild.owner if ctx.guild else False

@bot.event
async def on_ready():
    print(f"✅ Logado como {bot.user} - Prefixo: .")
    await bot.change_presence(activity=discord.Game(name=".pix | .ajuda"))

# ============ PIX ============
@bot.command()
async def setpix(ctx, *, chave: str = None):
    global CHAVE_PIX
    if not await e_dono(ctx):
        await ctx.send("❌ Só o dono pode mudar a chave PIX.")
        return
    if not chave:
        await ctx.send("Uso: `.setpix sua-chave-pix`")
        return
    CHAVE_PIX = chave.strip()
    with open("pix.txt", "w", encoding="utf-8") as f:
        f.write(CHAVE_PIX)
    await ctx.send("✅ Chave PIX atualizada com sucesso!")

@bot.command()
async def setnomepix(ctx, *, nome: str = None):
    global NOME_PIX
    if not await e_dono(ctx):
        return
    if not nome:
        await ctx.send("Uso: `.setnomepix Seu Nome`")
        return
    NOME_PIX = nome
    await ctx.send(f"✅ Nome do PIX atualizado para: {NOME_PIX}")

@bot.command()
async def verpix(ctx):
    if not await e_dono(ctx):
        return
    await ctx.send(f"Chave atual: `{CHAVE_PIX}`\nNome: {NOME_PIX}")

@bot.command()
async def pix(ctx):
    embed = discord.Embed(title="💳 Pagamento via PIX", color=discord.Color.green())
    embed.add_field(name="Chave PIX", value=f"`{CHAVE_PIX}`", inline=False)
    embed.add_field(name="Nome", value=NOME_PIX, inline=False)
    embed.add_field(name="Como comprar", value="Abra um ticket com `.ticket`", inline=False)
    await ctx.send(embed=embed)

# ============ GERAIS ============
@bot.command()
async def ping(ctx):
    await ctx.send(f"Pong! {round(bot.latency * 1000)}ms")

@bot.command()
async def ajuda(ctx):
    embed = discord.Embed(title="🤖 Comandos", color=discord.Color.blue())
    embed.add_field(name=".pix", value="Ver chave PIX", inline=False)
    embed.add_field(name=".ticket", value="Abrir ticket de compra", inline=False)
    embed.add_field(name=".ping", value="Ver ping", inline=False)
    await ctx.send(embed=embed)

# ============ TICKET ============
class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🛒 Comprar / Abrir Ticket", style=discord.ButtonStyle.green, custom_id="abrir_ticket")
    async def abrir_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        user = interaction.user
        for channel in guild.text_channels:
            if channel.topic == str(user.id):
                await interaction.response.send_message(f"Você já tem um ticket aberto: {channel.mention}", ephemeral=True)
                return
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True)
        }
        channel = await guild.create_text_channel(name=f"ticket-{user.name}", overwrites=overwrites, topic=str(user.id))
        embed = discord.Embed(title=f"🎫 Ticket de {user.name}", description="Escolha o produto e pague via PIX.", color=discord.Color.gold())
        embed.add_field(name="💳 Chave PIX", value=f"`{CHAVE_PIX}`", inline=False)
        embed.add_field(name="👤 Nome", value=NOME_PIX, inline=False)
        embed.add_field(name="📦 Produtos", value="VIP Mensal - R$ 15,00\nVIP Permanente - R$ 50,00\n1000 Moedas - R$ 10,00", inline=False)
        embed.add_field(name="📸 Comprovante", value="Depois de pagar, mande o comprovante aqui.", inline=False)
        await channel.send(f"{user.mention} Ticket criado!", embed=embed, view=FecharTicketView())
        await interaction.response.send_message(f"Ticket criado: {channel.mention}", ephemeral=True)

class FecharTicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label="🔒 Fechar Ticket", style=discord.ButtonStyle.red, custom_id="fechar_ticket")
    async def fechar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Fechando ticket em 5 segundos...", ephemeral=True)
        await asyncio.sleep(5)
        await interaction.channel.delete(reason="Ticket fechado")

@bot.command()
async def ticket(ctx):
    embed = discord.Embed(title="🛒 Loja - Abra seu Ticket", description="Clique no botão abaixo para abrir um ticket de compra.", color=discord.Color.green())
    embed.add_field(name="💳 Pagamento", value="Apenas via PIX", inline=False)
    await ctx.send(embed=embed, view=TicketView())

@bot.command()
async def setup(ctx):
    if not await e_dono(ctx):
        return
    await ctx.send(embed=discord.Embed(title="🛒 Loja - Abra seu Ticket", description="Clique no botão abaixo para abrir um ticket de compra.", color=discord.Color.green()), view=TicketView())
    await ctx.send("✅ Painel criado!")

# ============ RODAR ============
if not TOKEN:
    print("❌ ERRO: TOKEN não encontrado! Coloque em Variables no Render.")
else:
    bot.run(TOKEN)