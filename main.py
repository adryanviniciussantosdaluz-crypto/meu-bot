import discord, os, json
from discord.ext import commands
from discord import app_commands

bot = commands.Bot(command_prefix='!', intents=discord.Intents.all())
try:
    config = json.load(open('config.json'))
except:
    config = {'cargo': None, 'categoria': None, 'produtos': [], 'pix': None, 'banner': None, 'descricao': 'Escolha abaixo.', 'tickets': [{'nome': 'Receber produto', 'emoji': '🟢', 'descricao': 'Ja comprei'}, {'nome': 'Suporte', 'emoji': '👤', 'descricao': 'Duvida'}]}

def save():
    json.dump(config, open('config.json', 'w'), indent=4)

class TicketSel(discord.ui.Select):
    def __init__(self):
        o = [discord.SelectOption(label=t['nome'], description=t['descricao'], emoji=t['emoji']) for t in config['tickets']]
        super().__init__(placeholder='Abrir ticket', options=o, custom_id='tk')
    async def callback(self, i):
        g = i.guild
        cat = g.get_channel(config['categoria'])
        cargo = g.get_role(config['cargo']) if config['cargo'] else None
        ow = {g.default_role: discord.PermissionOverwrite(view_channel=False), i.user: discord.PermissionOverwrite(view_channel=True, send_messages=True), g.me: discord.PermissionOverwrite(view_channel=True, send_messages=True)}
        if cargo: ow[cargo] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        c = await g.create_text_channel(name='ticket-' + i.user.name, category=cat, overwrites=ow)
        e = discord.Embed(title='Ticket - ' + self.values[0], description='Ola ' + i.user.mention, color=0x2b2d31)
        await c.send(content=i.user.mention + (' ' + cargo.mention if cargo else ''), embed=e, view=Fechar())
        await i.response.send_message('Ticket: ' + c.mention, ephemeral=True)

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketSel())

class Fechar(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label='Fechar', style=discord.ButtonStyle.red, custom_id='fechar')
    async def f(self, i, b):
        await i.channel.delete()

class VendaSel(discord.ui.Select):
    def __init__(self):
        o = [discord.SelectOption(label=p['nome'], description='R$ ' + p['preco'], emoji='🛒') for p in config['produtos']]
        super().__init__(placeholder='Comprar', options=o, custom_id='vd')
    async def callback(self, i):
        p = [x for x in config['produtos'] if x['nome'] == self.values[0]][0]
        pix = config.get('pix') or 'Sem PIX'
        await i.response.send_message(f"**{p['nome']}** - R$ {p['preco']}\n{p.get('descricao','')}\n\nPIX (so voce ve): `{pix}`\n1. Pague\n2. Abra ticket Receber produto\n3. Mande comprovante", ephemeral=True)

class VendaView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if config['produtos']: self.add_item(VendaSel())

def loja_embed():
    e = discord.Embed(title='Loja', description=config['descricao'], color=0x00ff88)
    for p in config['produtos']:
        e.add_field(name=p['nome'], value=f"R$ {p['preco']}\n{p.get('descricao','')}", inline=False)
    if config.get('banner'): e.set_image(url=config['banner'])
    return e

painel = app_commands.Group(name='painel', description='Paineis')
cfg = app_commands.Group(name='config', description='Config')
prod = app_commands.Group(name='produto', description='Produtos')
emb = app_commands.Group(name='embed', description='Embeds')
tk = app_commands.Group(name='ticket', description='Tickets')
for g in [painel, cfg, prod, emb, tk]: bot.tree.add_command(g)

@painel.command(name='ticket', description='Painel ticket')
@app_commands.checks.has_permissions(administrator=True)
async def pt(i):
    await i.response.send_message(embed=discord.Embed(title='Atendimento', description='Escolha abaixo.', color=0x2b2d31), view=TicketView())

@painel.command(name='vendas', description='Painel vendas')
@app_commands.checks.has_permissions(administrator=True)
async def pv(i):
    await i.response.send_message(embed=loja_embed(), view=VendaView())

@cfg.command(name='cargo', description='Cargo suporte')
@app_commands.checks.has_permissions(administrator=True)
async def cc(i, cargo: discord.Role):
    config['cargo'] = cargo.id; save(); await i.response.send_message('Cargo salvo!', ephemeral=True)

@cfg.command(name='categoria', description='Categoria tickets')
@app_commands.checks.has_permissions(administrator=True)
async def ccat(i, categoria: discord.CategoryChannel):
    config['categoria'] = categoria.id; save(); await i.response.send_message('Categoria salva!', ephemeral=True)

@cfg.command(name='pix', description='PIX unico da loja')
@app_commands.checks.has_permissions(administrator=True)
async def cp(i, chave: str):
    config['pix'] = chave; save(); await i.response.send_message('PIX salvo! So aparece