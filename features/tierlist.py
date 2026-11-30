import asyncio
import io
import json
from typing import TypedDict, AsyncIterable

import discord
from PIL import Image, ImageDraw, ImageFont
from aiohttp import ClientSession
from discord import Interaction, SlashCommandGroup

from features import BaseAutoAddedCog
from utilitaires import ButtonModal, Embed, webhook_send
from utilitaires.steganography import extract_text, hide_text


class TierListError(Exception):
    pass


class ItemInfo(TypedDict):
    id: str
    image_url: str


class TierList:
    DEFAULT_UNRANKED = 'N/A'
    DEFAULT_TIERS_COLORS = {
        '10': '#FF0000',
        '9': '#FF6B00',
        '8': '#FFA500',
        '7': '#FFD700',
        '6': '#FFFF00',
        '5': '#90EE90',
        '4': '#00FF00',
        '3': '#00FFFF',
        '2': '#0080FF',
        '1': '#8B00FF',
        DEFAULT_UNRANKED: '#808080'
    }

    def __init__(
            self,
            tier_height: int = 150,
            item_size: int = 100,
            label_width: int = 80,
            tier_colors: dict[str, str] = None,
            background_color: str = '#1a1a1a',
            font_paths: list[str] = (
                    '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
                    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
            )
    ):
        self.tier_height = tier_height
        self.item_size = item_size
        self.label_width = label_width
        self.tier_colors = tier_colors if tier_colors else self.DEFAULT_TIERS_COLORS
        if not self.DEFAULT_UNRANKED in self.tier_colors:
            self.tier_colors[self.DEFAULT_UNRANKED] = self.DEFAULT_TIERS_COLORS[self.DEFAULT_UNRANKED]
        self.background_color = background_color
        self.font_paths = font_paths

    @property
    def tier_range(self):
        return list(self.tier_colors.keys())

    @staticmethod
    async def cover_as_image(url, session: ClientSession) -> Image.Image:
        try:
            async with session.get(url, timeout=10) as response:
                with io.BytesIO(await response.content.read()) as binary:
                    return Image.open(binary).convert('RGB')
        except asyncio.TimeoutError as exc:
            raise TierListError(f'Unable to retrieve image from {url}') from exc

    async def organize_by_rating(self, item_dict: dict[str, list[ItemInfo]]) -> dict[str, list[Image.Image]]:
        tiers = {i: [] for i in self.tier_range}
        async with ClientSession() as session:
            for tiername, items in item_dict.items():
                for item in items:
                    if image := await self.cover_as_image(item['image_url'], session):
                        tiers[tiername].append(image)

        return {k: v for k, v in tiers.items() if v}

    async def create_tier_list(
            self,
            tiers_data: dict[str, list[Image.Image]],
            items_per_row: int = None,
    ) -> Image.Image:
        if not tiers_data:
            raise TierListError("No data to create tier list")

        if items_per_row:
            max_items = items_per_row
        else:
            max_items = max(map(len, tiers_data.values()))

        width = self.label_width + (max_items * self.item_size) + 20

        total_height = 0
        for items in tiers_data.values():
            if items_per_row:
                rows_needed = (len(items) + items_per_row - 1) // items_per_row
            else:
                rows_needed = 1
            total_height += self.tier_height * rows_needed

        img = Image.new('RGB', (width, total_height), self.background_color)
        draw = ImageDraw.Draw(img)

        font = await self._load_arial_font(48)

        current_y = 0

        for tier_name, items in tiers_data.items():
            if items_per_row:
                rows_needed = (len(items) + items_per_row - 1) // items_per_row
            else:
                rows_needed = 1
            tier_total_height = self.tier_height * rows_needed

            await self._draw_tier_row(img, draw, tier_name, items, current_y, font, items_per_row, tier_total_height)
            current_y += tier_total_height

        return img

    async def generate_image(
            self,
            item_dict: dict[str, list[ItemInfo]],
            items_per_row: int = None,
    ) -> Image.Image:
        tiers = await self.organize_by_rating(item_dict)
        return await self.create_tier_list(tiers, items_per_row)

    @classmethod
    def list_to_ids(cls, items: dict[str, list[ItemInfo]] | list[ItemInfo]) -> dict[str, list[str]]:
        payload = items
        if isinstance(items, list):
            payload = {cls.DEFAULT_UNRANKED: items}
        return {tiername: list(map(lambda data: data['id'], item_list)) for tiername, item_list in payload.items()}

    @classmethod
    def list_to_dumps(cls, item_dict: dict[str, list[ItemInfo]], dump_raw: bool = False) -> str:
        return json.dumps(cls.list_to_ids(item_dict) if not dump_raw else item_dict)

    async def as_discord_file(
            self,
            item_dict: dict[str, list[ItemInfo]],
            filename: str = 'tierlist.png',
            dump_raw: bool = False
    ) -> discord.File:
        tierlist = await self.generate_image(item_dict)
        stegano = hide_text(tierlist, self.list_to_dumps(item_dict, dump_raw))
        with io.BytesIO() as binary:
            stegano.save(binary, 'PNG', optimize=True, compress_level=9)
            binary.seek(0)
            return discord.File(fp=binary, filename=filename)

    @staticmethod
    async def load_from_discord(attachment: discord.Attachment) -> dict[str, list[ItemInfo]]:
        with io.BytesIO(await attachment.read()) as binary:
            tierlist = Image.open(binary).convert('RGB')
            extracted = extract_text(tierlist)
            return json.loads(extracted)

    async def _load_arial_font(self, size) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
        for font_path in self.font_paths:
            try:
                return ImageFont.truetype(font_path, size)
            except:
                continue
        return ImageFont.load_default()

    async def _draw_tier_row(
            self,
            img: Image.Image,
            draw: ImageDraw.ImageDraw,
            tier_name: str,
            items: list[Image.Image],
            y_pos: int,
            tier_font: ImageFont.ImageFont,
            items_per_row: int = None,
            tier_total_height: int = None
    ) -> None:
        color = self.tier_colors.get(tier_name, '#808080')

        if tier_total_height is None:
            tier_total_height = self.tier_height

        draw.rectangle([0, y_pos, self.label_width, y_pos + tier_total_height],
                       fill=color, outline='#000000', width=2)

        bbox = tier_font.getbbox(tier_name)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        text_x = (self.label_width - text_width) // 2
        text_y = y_pos + (tier_total_height - text_height) // 2

        stroke_width = 2
        for adj_x in range(-stroke_width, stroke_width + 1):
            for adj_y in range(-stroke_width, stroke_width + 1):
                if adj_x != 0 or adj_y != 0:
                    draw.text((text_x + adj_x, text_y + adj_y), tier_name,
                              fill='#FFFFFF', font=tier_font)

        draw.text((text_x, text_y), tier_name, fill='#000000', font=tier_font)

        current_x = self.label_width
        current_row_y = y_pos
        items_in_current_row = 0

        if items_per_row is None:
            items_per_row = len(items)

        for image in items:
            await self._draw_item(img, image, current_x, current_row_y)
            current_x += self.item_size
            items_in_current_row += 1

            if items_in_current_row >= items_per_row:
                current_x = self.label_width
                current_row_y += self.tier_height
                items_in_current_row = 0

    async def _draw_item(
            self,
            image_complete: Image.Image,
            item: Image.Image,
            x: int,
            y: int
    ) -> None:
        item.thumbnail((self.item_size - 4, self.tier_height - 4), Image.Resampling.LANCZOS)

        offset_x = x + (self.item_size - item.width) // 2
        offset_y = y + (self.tier_height - item.height) // 2

        image_complete.paste(item, (offset_x, offset_y))

        draw = ImageDraw.Draw(image_complete)
        draw.rectangle(
            [
                offset_x - 1,
                offset_y - 1,
                offset_x + item.width,
                offset_y + item.height
            ],
            outline='#ffffff',
            width=1
        )


class UserTierList(TierList):
    @staticmethod
    def payload_from_user(user: discord.User) -> ItemInfo:
        return {
            'id': user.id,
            'image_url': user.display_avatar.url
        }

    @classmethod
    async def get_user_list_unranked(cls, guild: discord.Guild, include_bots: bool = False) -> AsyncIterable[ItemInfo]:
        async for member in guild.fetch_members(limit=None):
            if include_bots or not member.bot:
                yield cls.payload_from_user(member)

    async def from_guild(
            self,
            guild: discord.Guild,
            include_bots: bool = False
    ) -> tuple[discord.File, dict[str, list[ItemInfo]]]:
        user_list = {
            TierList.DEFAULT_UNRANKED: [info async for info in self.get_user_list_unranked(guild, include_bots)]}
        return await self.as_discord_file(
            user_list,
            filename=f'tierlist_{guild.name.replace(' ', '_')}.png',
            dump_raw=True
        ), user_list


class MoveUsersTierlistRanks(discord.ui.DesignerModal):
    def __init__(self, tierlist: TierList, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tierlist = tierlist
        self.add_item(
            discord.ui.Label(
                'Déplacer des gens',
                item=discord.ui.Select(
                    select_type=discord.ComponentType.user_select,
                    max_values=25,
                    placeholder='Personnes concernées'
                )
            )
        )
        self.add_item(
            discord.ui.Label(
                'Nouveau rang',
                item=discord.ui.Select(
                    options=[
                        discord.SelectOption(label=tier, default=tier == tierlist.DEFAULT_UNRANKED)
                        for tier in tierlist.tier_range
                    ],
                    min_values=1,
                    max_values=1
                )
            )
        )

    async def callback(self, interaction: Interaction):
        user_dict = await TierList.load_from_discord(interaction.message.attachments[0])
        users: list[discord.User] = self.children[0].item.values
        user_ids = list(map(lambda user: str(user.id), users))
        rank = str(self.children[1].item.values[0])
        await interaction.respond(
            f'Traitement en cours ... Déplacement de {len(users)} personnes vers le rang {rank}',
            ephemeral=True,
            delete_after=5
        )
        all_users = sum(user_dict.values(), [])
        users_data = dict()
        for user in all_users:
            users_data[user['id']] = user
        new_dict = dict()
        for tier in self.tierlist.tier_range:
            data = user_dict.get(tier, list())
            for idx, user in reversed(list(enumerate(data))):
                if str(user['id']) in user_ids:
                    del data[idx]
            if tier == rank:
                data.extend(users_data.get(user.id, UserTierList.payload_from_user(user)) for user in users)
            new_dict[tier] = data
        await interaction.followup.send(
            file=await self.tierlist.as_discord_file(
                new_dict,
                filename=f'tierlist_{interaction.guild.name.replace(' ', '_')}.png',
                dump_raw=True
            ),
            view=EditTierlistView(self.tierlist),
            ephemeral=True
        )


class ReorderUsersTierlist(discord.ui.DesignerModal):
    """
    Pas encore utilisé en production, template pour potentiellement plus tard
    """

    def __init__(self, tierlist: TierList, user_ids: list[str], *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tierlist = tierlist
        self.userlist = userlist
        self.add_item(
            discord.ui.Label(
                'Choisir le rang',
                item=discord.ui.Select(
                    options=[
                        discord.SelectOption(label=tier)
                        for tier in tierlist.tier_range
                    ]
                )
            )
        )
        self.add_item(
            discord.ui.Label(
                'Qui déplacer',
                item=discord.ui.Select(
                    options=user_ids
                )
            )
        )

    async def callback(self, interaction: Interaction):
        raise NotImplementedError()


class GetUsersFromTierlist(discord.ui.Button):
    def __init__(self, *args, **kwargs):
        kwargs['custom_id'] = kwargs.get('custom_id', str(id(self.__class__)))
        super().__init__(*args, **kwargs)

    async def callback(self, interaction: Interaction):
        user_dict = await TierList.load_from_discord(interaction.message.attachments[0])
        embed = Embed(title='Tierlist', guild=interaction.guild)
        for tier, user_ids in user_dict.items():
            if value := '\n'.join(map(lambda user_id: f'<@{user_id}>', user_ids)):
                embed.add_field(name=tier, value=value)
        await interaction.respond(embed=embed, ephemeral=True)


class GetUsersFromTierlistView(discord.ui.View):
    def __init__(self, *args, **kwargs):
        kwargs['timeout'] = kwargs.get('timeout', None)
        super().__init__(*args, **kwargs)
        self.add_item(GetUsersFromTierlist(label='Qui ?'))


class ButtonSendTierlist(discord.ui.Button):
    def __init__(self, tierlist: TierList, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tierlist = tierlist

    async def callback(self, interaction: Interaction):
        user_dict = await TierList.load_from_discord(interaction.message.attachments[0])
        del user_dict[self.tierlist.DEFAULT_UNRANKED]  # Supprime les gens non classés
        await interaction.respond(
            f'Génération de la tierlist finale avec {sum(map(len, user_dict.values()))} personnes',
            ephemeral=True
        )
        await webhook_send(
            channel=interaction.channel,
            file=await self.tierlist.as_discord_file(
                user_dict,
                filename=f'tierlist_{interaction.guild.name.replace(' ', '_')}.png',
                dump_raw=False
            ),
            view=GetUsersFromTierlistView(),
            username=interaction.user.display_name,
            avatar_url=interaction.user.display_avatar.url
        )


class EditTierlistView(discord.ui.View):
    def __init__(self, tierlist: TierList, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_item(
            ButtonModal(
                MoveUsersTierlistRanks(
                    tierlist,
                    title='Changer de rang'
                ),
                label='Changer de rang'
            )
        )
        self.add_item(
            ButtonSendTierlist(
                tierlist,
                label='Envoyer'
            )
        )


class TierListGenerator(BaseAutoAddedCog):
    TIERLIST_GROUP = SlashCommandGroup('tierlist', guild_only=True)

    async def on_ready(self):
        self.bot.add_view(GetUsersFromTierlistView())

    @TIERLIST_GROUP.command(description="Crée une tierlist à partir des membres du serveur")
    @discord.option(
        name='include_bots',
        description='Ajoute automatiquement les bots à la tier list.'
    )
    async def create(self, ctx: discord.ApplicationContext, include_bots: bool = False):
        await ctx.defer(ephemeral=True)
        tierlist = UserTierList()
        tierlist_file, userdict = await tierlist.from_guild(ctx.guild, include_bots)
        await ctx.respond(file=tierlist_file, view=EditTierlistView(tierlist))
