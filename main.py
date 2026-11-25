import discord
from discord.ext import commands
from discord import app_commands
import os
import json

intents = discord.Intents.all()
bot = commands.Bot(command_prefix='!', intents=intents)

ARQ = 'config.json'

def carregar():
    try:
        with open(ARQ, 'r') as f:
            return json.load(f)
    except:
        return {
            'cargo': None,
            'categoria': None,
            'produtos': [],
            'pix': None,
            'banner': None,
            'descricao_loja': 'Selecione o produto abaixo.',
            'tickets': [
                {'nome': 'Receber produto', 'emoji': '🟢', 'descricao': 'Ja comprei'},
                {'nome': 'Problemas', 'emoji': '⚠️', 'descricao': 'Problema'},
                {'nome': 'Reembolso', 'emoji': '🤲', 'descricao': 'Reembolso'},
                {'nome': 'Suporte', 'emoji': '👤', 'descricao': 'Duvida'}
            ]
        }

def salvar():
    with open(ARQ, 'w') as f:
        json.dump(config, f, indent=4)

config = carregar()

class TicketSelect(discord.ui.Select):
    def __init__(self):
        opts = []
        for t in config.get('tickets', []):
            o = discord.SelectOption(
                label=t['nome'][:100],
                description=t.get('descricao', '')[:100],
                emoji=t.get('emoji', '🎫')
            )
            opts.append(o)
        super().__init__(
            placeholder='Selecione o ticket',
            options=opts,
            custom_id='ticket_select'
        )

    async def callback(self, interaction):
        guild = interaction.guild
        if not config['categoria']:
            await interaction.response.send_message(
                'Use /config categoria',
                ephemeral=True
            )
            return
        categoria = guild.get_channel(config['categoria'])
        cargo = None
        if config['cargo']:
            cargo = guild.get_role(config['cargo'])
        for ch in guild.text_channels:
            nome = 'ticket-' + interaction.user.name.lower()
            if ch.name == nome:
                await interaction.response.send_message(
                    'Voce ja tem ticket: ' + ch.mention,
                    ephemeral=True
                )
                return
        ow = {}
        ow[guild.default_role] = discord.PermissionOverwrite(
            view_channel=False
        )
        ow[interaction.user] = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True
        )
        ow[guild.me] = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True
        )
        if cargo:
            ow[cargo] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True
            )
        canal = await guild.create_text_channel(
            name='ticket-' + interaction.user.name,
            category=categoria,
            overwrites=ow
        )
        embed = discord.Embed(
            title='Ticket - ' + self.values[0],
            description='Ola ' + interaction.user.mention,
            color=0x2b2d31
        )
        texto = interaction.user.mention
        if cargo:
            texto = texto + ' ' + cargo.mention
        await canal.send(
            content=texto,
            embed=embed,
            view=FecharView()
        )
        await interaction.response.send_message(
            'Ticket criado: ' + canal.mention,
            ephemeral=True
        )

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if config.get('tickets'):
            self.add_item(TicketSelect())

class FecharView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label='Fechar Ticket',
        style=discord.ButtonStyle.red,
        custom_id='fechar'
    )
    async def fechar(self, interaction, button):
        await interaction.response.send_message('Fechando...')
        await interaction.channel.delete()

class VendasSelect(discord.ui.Select):
    def __init__(self):
        opts = []
        for p in config['produtos']:
            desc = 'R$ ' + p['preco']
            o = discord.SelectOption(
                label=p['nome'][:100],
                description=desc[:100],
                emoji='🛒'
            )
            opts.append(o)
        super().__init__(
            placeholder='Selecione o produto',
            options=opts,
            custom_id='vendas_select'
        )

    async def callback(self, interaction):
        prod = None
        for p in config['produtos']:
            if p['nome'][:100] == self.values[0]:
                prod = p
        pix = config.get('pix')
        if not pix:
            pix = 'PIX nao configurado'
        msg = 'Voce escolheu ' + prod['nome']
        msg = msg + ' - R$ ' + prod['preco']
        msg = msg + '\n' + prod.get('descricao', '')
        msg = msg + '\n\nPIX (so voce ve): ' + pix
        msg = msg + '\n\n1. Faca o PIX'
        msg = msg + '\n2. Abra ticket Receber produto'
        msg = msg + '\n3. Mande o comprovante'
        await interaction.response.send_message(
            msg,
            ephemeral=True
        )

class VendasView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if config['produtos']:
            self.add_item(VendasSelect())

def fazer_embed_loja():
    embed = discord.Embed(
        title='Loja',
        description=config.get('descricao_loja', ''),
        color=0x00ff88
    )
    for p in config['produtos']:
        v = 'Preco: R$ ' + p['preco']
        v = v + '\n' + p.get('descricao', '')
        embed.add_field(
            name=p['nome'],
            value=v,
            inline=False
        )
    if config.get('banner'):
        embed.set_image(url=config['banner'])
    return embed

painel = app_commands.Group(
    name='painel',
    description='Criar paineis'
)
config_group = app_commands.Group(
    name='config',
    description='Configurar o bot'
)
produto = app_commands.Group(
    name='produto',
    description='Gerenciar produtos'
)
embed_group = app_commands.Group(
    name='embed',
    description='Criar embeds'
)
ticket_group = app_commands.Group(
    name='ticket',
    description='Gerenciar tickets'
)
bot.tree.add_command(painel)
bot.tree.add_command(config_group)
bot.tree.add_command(produto)
bot.tree.add_command(embed_group)
bot.tree.add_command(ticket_group)

@painel.command(name='ticket', description='Criar painel ticket')
@app_commands.checks.has_permissions(administrator=True)
async def painel_ticket(interaction):
    if not config.get('tickets'):
        await interaction.response.send_message(
            'Use /ticket adicionar',
            ephemeral=True
        )
        return
    embed = discord.Embed(
        title='Central de Atendimento',
        description='Selecione abaixo.',
        color=0x2b2d31
    )
    await interaction.response.send_message(
        embed=embed,
        view=TicketView()
    )

@painel.command(name='vendas', description='Criar painel vendas')
@app_commands.checks.has_permissions(administrator=True)
async def painel_vendas(interaction):
    if not config['produtos']:
        await interaction.response.send_message(
            'Use /produto adicionar',
            ephemeral=True
        )
        return
    await interaction.response.send_message(
        embed=fazer_embed_loja(),
        view=VendasView()
    )

@config_group.command(name='cargo', description='Definir cargo')
@app_commands.checks.has_permissions(administrator=True)
async def config_cargo(interaction, cargo: discord.Role):
    config['cargo'] = cargo.id
    salvar()
    await interaction.response.send_message(
        'Cargo salvo: ' + cargo.mention,
        ephemeral=True
    )

@config_group.command(name='categoria', description='Definir categoria')
@app_commands.checks.has_permissions(administrator=True)
async def config_categoria(interaction, categoria: discord.CategoryChannel):
    config['categoria'] = categoria.id
    salvar()
    await interaction.response.send_message(
        'Categoria salva: ' + categoria.name,
        ephemeral=True
    )

@config_group.command(name='pix', description='Definir PIX unico')
@app_commands.checks.has_permissions(administrator=True)
async def config_pix(interaction, chave: str):
    config['pix'] = chave
    salvar()
    await interaction.response.send_message(
        'PIX salvo!',
        ephemeral=True
    )

@config_group.command(name='banner', description='Colocar banner')
@app_commands.checks.has_permissions(administrator=True)
async def config_banner(interaction, link_da_imagem: str):
    config['banner'] = link_da_imagem
    salvar()
    await interaction.response.send_message(
        'Banner salvo!',
        ephemeral=True
    )

@config_group.command(name='descricao', description='Mudar descricao loja')
@app_commands.checks.has_permissions(administrator=True)
async def config_descricao(interaction, texto: str):
    config['descricao_loja'] = texto
    salvar()
    await interaction.response.send_message(
        'Descricao atualizada!',
        ephemeral=True
    )

@ticket_group.command(name='adicionar', description='Adicionar ticket')
@app_commands.checks.has_permissions(administrator=True)
async def ticket_add(interaction, nome: str, descricao: str, emoji: str = '🎫'):
    novo = {'nome': nome, 'descricao': descricao, 'emoji': emoji}
    config['tickets'].append(novo)
    salvar()
    await interaction.response.send_message(
        'Ticket adicionado: ' + nome,
        ephemeral=True
    )

@ticket_group.command(name='remover', description='Remover ticket')
@app_commands.checks.has_permissions(administrator=True)
async def ticket_remover(interaction, nome: str):
    antes = len(config['tickets'])
    nova = []
    for t in config['tickets']:
        if t['nome'].lower() != nome.lower():
            nova.append(t)
    config['tickets'] = nova
    salvar()
    depois = len(config['tickets'])
    if depois < antes:
        await interaction.response.send_message(
            'Removido!',
            ephemeral=True
        )
    else:
        await interaction.response.send_message(
            'Nao achei.',
            ephemeral=True
        )

@ticket_group.command(name='lista', description='Ver tickets')
async def ticket_lista(interaction):
    if not config.get('tickets'):
        await interaction.response.send_message(
            'Nenhum ticket.',
            ephemeral=True
        )
        return
    txt = ''
    for t in config['tickets']:
        txt = txt + t.get('emoji', '') + ' '
        txt = txt + t['nome'] + ' - '
        txt = txt + t.get('descricao', '') + '\n'
    await interaction.response.send_message(
        'Tickets:\n' + txt,
        ephemeral=True
    )

@ticket_group.command(name='limpar', description='