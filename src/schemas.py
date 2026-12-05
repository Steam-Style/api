from datetime import date

from pydantic import BaseModel, Field

EXAMPLE_ASSETS = "https://shared.fastly.steamstatic.com/community_assets/images/items/534380"


class ImageSizes(BaseModel):
    """
    An image in the sizes Steam provides. Animated avatars, frames and stickers only move in the small version.
    """

    large: str | None = Field(
        description="URL of the large version", examples=[f"{EXAMPLE_ASSETS}/4a85f77cbdb6b67057858d93a61e157ffc374b8c.jpg"])
    small: str | None = Field(
        description="URL of the small version", examples=[f"{EXAMPLE_ASSETS}/deb70e9ed015c524581f96beb9a477146936ceda.png"])


class WebmVideos(BaseModel):
    """
    WebM versions of a video.
    """

    large: str | None = Field(
        description="URL of the full size video",
        examples=[f"{EXAMPLE_ASSETS}/5adfa32bf0f5f7414a2d2546904160e416ae8517.webm"],
    )
    small: str | None = Field(
        description="URL of the preview sized video, sometimes a zoomed in crop",
        examples=[f"{EXAMPLE_ASSETS}/bb76f65654b8b2db59b3611810014202ecd8bfb3.webm"],
    )


class Mp4Videos(BaseModel):
    """
    MP4 versions of a video.
    """

    large: str | None = Field(
        description="URL of the full size video",
        examples=[f"{EXAMPLE_ASSETS}/36d92e465af833290ff1def5b2de70c8c534a81d.mp4"],
    )
    small: str | None = Field(
        description="URL of the preview sized video, sometimes a zoomed in crop",
        examples=[f"{EXAMPLE_ASSETS}/3e61025052ae091bdfa6fb9776f23dfdac738dda.mp4"],
    )


class Videos(BaseModel):
    """
    Videos of animated items, in both formats Steam provides.
    """

    webm: WebmVideos
    mp4: Mp4Videos


class Assets(BaseModel):
    """
    Images and videos of an item.
    """

    images: ImageSizes
    videos: Videos


class ItemDetails(BaseModel):
    """
    What the item is and what it looks like.
    """

    id: int = Field(description="Item ID, the same as its ID in the Points Shop", examples=[198096])
    name: str | None = Field(description="Item name", examples=["Dying Light 2 Stay Human Profile"])
    title: str | None = Field(description="Title shown in the Points Shop", examples=["Dying Light 2 Stay Human Profile"])
    description: str | None = Field(description="Description shown in the Points Shop", examples=[None])
    internal_description: str | None = Field(
        description="Steam's own description of the item", examples=["Dying Light 2 Stay Human Profile"])
    category: str = Field(
        description="One of `avatars`, `avatar frames`, `profile backgrounds`, `mini-profile backgrounds`, "
        "`game profiles`, `emoticons`, `animated stickers`, `chat effects`, `steam deck keyboards` "
        "or `steam startup movies`",
        examples=["game profiles"],
    )
    point_cost: int = Field(description="Price in Steam points", examples=[10000])
    animated: bool = Field(description="Whether the item moves", examples=[False])
    transparent: bool = Field(description="Whether the image has transparent parts", examples=[False])
    tiled: bool = Field(description="Whether the background repeats as a pattern", examples=[False])
    available: bool = Field(
        default=True,
        description="Whether the Points Shop still sells the item. Items it stopped selling stay in the catalogue",
        examples=[True],
    )
    sold_separately: bool = Field(
        default=True,
        description=(
            "Whether the item can be bought on its own. False for the parts of a game profile, see `game_profile`, "
            "and for items that aren't for sale, like event rewards and the Steam Deck profile"
        ),
        examples=[True],
    )
    game_profile: int | None = Field(
        default=None,
        description="ID of the game profile the item comes with, null when it isn't part of one",
        examples=[None],
    )
    assets: Assets


class App(BaseModel):
    """
    The game or event the item comes from.
    """

    id: int = Field(description="Steam app ID", examples=[534380])
    name: str | None = Field(description="App name", examples=["Dying Light 2: Reloaded Edition"])
    icon: str | None = Field(
        description="URL of the app icon",
        examples=["https://shared.fastly.steamstatic.com/community_assets/images/apps/534380/4036cc941abaeeed5ee8bd433ca69388723f7f19.jpg"],
    )
    type: str | None = Field(
        default=None,
        description=(
            "Steam's type for the app, like `Game`, or `Config` for Steam's sales and events. Only on items added or "
            "changed since November 2026"
        ),
        examples=["Game"],
    )
    content_descriptors: list[int] = Field(
        default_factory=list,
        description=(
            "Steam's content descriptors for the app: 1 some nudity or sexual content, 2 frequent violence or gore, "
            "3 adult only sexual content, 4 frequent nudity or sexual content, 5 general mature content. Only on items "
            "added or changed since November 2026"
        ),
        examples=[[2, 5]],
    )


class MarketLinks(BaseModel):
    """
    Community Market links. Most Points Shop items can't be sold, so these may lead to an empty page.
    """

    item: str | None = Field(
        description="Link to the item's market page",
        examples=["https://steamcommunity.com/market/listings/753/534380-Dying%20Light%202%20Stay%20Human%20Profile"],
    )
    app: str | None = Field(
        description="Link to every market item from the same app",
        examples=["https://steamcommunity.com/market/search?appid=753&category_753_Game%5B%5D=tag_app_534380"],
    )


class PointsShopLinks(BaseModel):
    """
    Points Shop links.
    """

    item: str | None = Field(
        description="Link to the item in the Points Shop",
        examples=["https://store.steampowered.com/points/shop/reward/198096"],
    )
    app: str | None = Field(
        description="Link to every Points Shop item from the same app",
        examples=["https://store.steampowered.com/points/shop/app/534380"],
    )


class Urls(BaseModel):
    """
    Links to the item on Steam.
    """

    market: MarketLinks
    points_shop: PointsShopLinks


class Timestamps(BaseModel):
    """
    When the item was added and changed, in UTC.
    """

    created_at: str | None = Field(description="When the item was added to the Points Shop", examples=["2022-12-16T12:20:07Z"])
    updated_at: str | None = Field(description="When Steam last changed the item", examples=["2026-04-02T20:43:19Z"])
    available_at: str | None = Field(description="When the item goes on sale, if it's limited", examples=[None])
    unavailable_at: str | None = Field(description="When the item stops being sold, if it's limited", examples=[None])
    usable_duration_seconds: int = Field(description="How long the item lasts after buying it, 0 for forever", examples=[0])
    removed_at: str | None = Field(
        default=None, description="When the item was found to be gone from the Points Shop", examples=[None])
    added_at: str | None = Field(
        default=None,
        description="When Steam Style first found the item, null for items found before November 2026",
        examples=["2026-11-29T14:02:11Z"],
    )


class ProfilePart(Assets):
    """
    One of the items a game profile applies.
    """

    animated: bool = Field(description="Whether this part moves", examples=[True])


class ProfileTheme(BaseModel):
    """
    The colors a game profile gives a Steam profile.
    """

    name: str | None = Field(
        description="`GameProfile` for a theme made for the game, otherwise one of Steam's shared themes",
        examples=["GameProfile"],
    )
    colors: dict[str, str] | None = Field(
        description="The theme's CSS variables without the leading dashes, like `gradient-background`",
        examples=[{"gradient-background": "rgba(255, 255, 255, 0)", "btn-background": "rgba(0, 0, 0, .2)"}],
    )


class GameProfile(BaseModel):
    """
    What a game profile applies to a Steam profile. Parts the game profile doesn't include are null.
    """

    theme: ProfileTheme
    background: ProfilePart | None
    mini_profile: ProfilePart | None
    avatar: ProfilePart | None
    frame: ProfilePart | None


class Item(BaseModel):
    """
    An item from the Points Shop.
    """

    item: ItemDetails
    app: App
    urls: Urls
    timestamps: Timestamps
    profile: GameProfile | None = Field(
        default=None,
        description="Only on game profiles. Null while the profile hasn't been fetched from Steam yet",
    )


class UnderstoodApp(BaseModel):
    """
    A game named in the query.
    """

    id: int = Field(description="Steam app ID", examples=[1145360])
    name: str = Field(description="App name", examples=["Hades"])


class Understood(BaseModel):
    """
    What the words of a query said about the kind of item. Kinds of item and properties filter the results, and games
    rank their items higher. Pass a part as `literal` to search its words as they are.
    """

    query: str | None = Field(
        description="What the items should look like, with game names written out, null if nothing",
        examples=["hades cat"],
    )
    animated: bool | None = Field(description="`animated` or `static` in the query", examples=[True])
    tiled: bool | None = Field(description="`tiled` in the query", examples=[None])
    transparent: bool | None = Field(description="`transparent` in the query", examples=[None])
    free: bool | None = Field(default=None, description="`free` in the query", examples=[None])
    categories: list[str] = Field(description="Categories named in the query", examples=[["profile backgrounds"]])
    apps: list[UnderstoodApp] = Field(description="Games named in the query")


class SearchResults(BaseModel):
    """
    A page of search results.
    """

    results: list[Item]
    understood: Understood | None = Field(
        default=None,
        description="What the words of the query said about the kind of item, null when the query was searched as it is",
    )
    owned_games: int | None = Field(
        default=None,
        description="How many games `owner` owns, null without `owner` or when the account's game details are private",
    )


class PropertyCounts(BaseModel):
    """
    How many items a property filter would leave, with every other filter as it is.
    """

    only: int = Field(description="With `true`, the items that have the property", examples=[1840])
    hide: int = Field(description="With `false`, the items that don't", examples=[10610])


class SearchCount(BaseModel):
    """
    How many items pass the filters, and what each property filter would leave. A property filter that would leave
    none of them, or all of them, can't change the results.
    """

    total: int = Field(description="How many items pass the filters", examples=[12450])
    animated: PropertyCounts
    tiled: PropertyCounts
    transparent: PropertyCounts


class ItemBatch(BaseModel):
    """
    Several items, fetched by ID.
    """

    items: list[Item]


class PopularityDay(BaseModel):
    """
    Where an item stood in the Points Shop's popular order on one day.
    """

    day: date = Field(description="The day, in UTC", examples=["2026-11-28"])
    rank: int = Field(description="Place among every item, 1 being the most popular", examples=[4213])
    category_rank: int = Field(
        description="Place among the items of the same category, 1 being the most popular", examples=[12])


class Popularity(BaseModel):
    """
    An item's place in the Points Shop's popular order, once a day.
    """

    item_id: int = Field(description="Item ID", examples=[198096])
    days: list[PopularityDay] = Field(description="One entry per saved day, oldest first")


class ItemSummary(BaseModel):
    """
    An item ID with when it last changed.
    """

    id: int = Field(description="Item ID", examples=[198096])
    updated_at: str | None = Field(description="When Steam last changed the item", examples=["2026-04-02T20:43:19Z"])


class AddedItems(BaseModel):
    """
    A page of items Steam Style found since a given time.
    """

    items: list[Item]
    next_cursor: int | None = Field(
        description="Pass as `cursor` to get the next page, null on the last page", examples=[None])


class ItemList(BaseModel):
    """
    A page of item IDs.
    """

    items: list[ItemSummary]
    total: int = Field(description="How many items there are in total", examples=[157000])
    next_cursor: int | None = Field(
        description="Pass as `cursor` to get the next page, null on the last page", examples=[198097])


class AppCategory(BaseModel):
    """
    How many items of one kind an app has.
    """

    category: str = Field(description="Item category", examples=["emoticons"])
    items: int = Field(description="Items of this kind", examples=[9])
    for_sale: int = Field(description="How many of them the Points Shop still sells", examples=[9])


class AppOverview(BaseModel):
    """
    A game or Steam event with items in the Points Shop.
    """

    id: int = Field(description="Steam app ID", examples=[534380])
    name: str = Field(description="App name", examples=["Dying Light 2 Stay Human"])
    icon: str | None = Field(
        description="URL of the app icon",
        examples=["https://shared.fastly.steamstatic.com/community_assets/images/apps/534380/4036cc941abaeeed5ee8bd433ca69388723f7f19.jpg"],
    )
    event: bool = Field(description="Whether it's one of Steam's own sales or events rather than a game", examples=[False])
    adult: bool = Field(
        description="Whether Steam marks it as Adult Only Sexual Content or Frequent Nudity or Sexual Content",
        examples=[False],
    )
    items: int = Field(description="How many items it has", examples=[23])
    for_sale: int = Field(description="How many of them the Points Shop still sells", examples=[23])
    categories: list[AppCategory] = Field(description="Its items by kind, the kind with the most first")
    popularity_rank: int | None = Field(
        description="The rank of its most popular item in the Points Shop's popular order, null when none is ranked",
        examples=[412],
    )
    artwork: str | None = Field(
        default=None,
        description=(
            "An event's official artwork: the titled picture Steam shared for it, from the front page during a seasonal "
            "sale or from the event's own page, otherwise the artwork the Points Shop shows at the top of the app's page"
        ),
        examples=["https://shared.fastly.steamstatic.com/store_item_assets/steam/clusters/seasonalsales/bde830a37e773c5131fdd3c1/307d9145ec944876d3711818318fcc97bc7fd403/share_image_english.jpg"],
    )
    started_on: str | None = Field(
        default=None,
        description=(
            "The day an event started: the day Steam gave it for some past events, otherwise the day its first item came "
            "out. Null for games"
        ),
        examples=["2026-06-25"],
    )
    first_item_at: str | None = Field(
        description="When its first item came out: when it was created or went on sale, whichever was earlier",
        examples=["2026-06-25T17:00:00Z"],
    )
    newest_item_at: str | None = Field(
        description="When its newest item was added to the Points Shop", examples=["2026-06-25T17:00:00Z"])
    preview: Item | None = Field(
        default=None,
        description="Its most popular item, a background where it has one, to show what its items look like. Only when "
        "asked for in lists",
    )


class AppList(BaseModel):
    """
    A page of games and events.
    """

    apps: list[AppOverview]
    total: int = Field(description="How many apps match in total", examples=[11250])


class UpcomingEvent(BaseModel):
    """
    A sale or fest on Steam's calendar that hasn't started yet.
    """

    name: str = Field(description="What Steam calls it", examples=["Winter Sale 2026"])
    kind: str = Field(description="`sale` for seasonal sales, `fest` for themed fests, `next_fest` for Next Fest", examples=["sale"])
    starts_on: str | None = Field(description="First day, null when Steam hasn't set the dates yet", examples=["2026-12-17"])
    ends_on: str | None = Field(description="Last day, null when Steam hasn't set the dates yet", examples=["2027-01-04"])


class EventOverview(BaseModel):
    """
    Steam's events: the ones running now, the ones coming up, and earlier ones.
    """

    current: list[AppOverview] = Field(
        description="Events running now on Steam's calendar or with items added in the last two weeks, newest first")
    upcoming: list[UpcomingEvent] = Field(description="Events on Steam's calendar that haven't started, soonest first")
    past: list[AppOverview] = Field(description="Earlier events, latest first. Many of their items are still sold")


class GenerateRequest(BaseModel):
    """
    What to build profiles around. Give at least one of `prompt`, `colors`, `keep` or `app_id`, or a `game_profile`
    whose background stays.
    """

    prompt: str | None = Field(
        default=None, max_length=200, description="What the profile should look like", examples=["neon city at night"])
    colors: list[str] | None = Field(
        default=None,
        max_length=5,
        description="Hex colors the profile should have. When left out, colors named in the prompt, like black, are used",
        examples=[["#1a9fff"]],
    )
    keep: dict[str, int] | None = Field(
        default=None,
        description="Items to keep, by part: `background`, `mini_profile`, `avatar` or `frame`. The rest is found around them",
        examples=[{"avatar": 430398}],
    )
    game_profile: int | None = Field(
        default=None,
        description=(
            "A game profile to keep. Its theme is used in every option, and when `background` isn't one of the parts, "
            "the rest is matched to the game profile's background"
        ),
        examples=[None],
    )
    theme: str | None = Field(
        default=None,
        description=(
            "One of Steam's free themes to use in every option: `default`, `summer`, `midnight`, `steel`, `cosmic` or "
            "`darkMode`. Backgrounds that suit it rank higher. Use `game_profile` for a game profile's theme"
        ),
        examples=[None],
    )
    parts: list[str] | None = Field(
        default=None,
        description="The parts to fill, all four when left out",
        examples=[["background", "avatar", "frame"]],
    )
    app_id: int | None = Field(
        default=None, description="Game the background comes from. The other parts lean towards it", examples=[1145360])
    animated: bool | None = Field(
        default=None, description="True for an animated background, false for a still one", examples=[None])
    budget: int | None = Field(default=None, ge=0, description="Most points the profile may cost", examples=[5000])
    exclude: list[int] = Field(
        default_factory=list,
        max_length=300,
        description="Items not to use, like the ones already shown, for a new round of options",
        examples=[[]],
    )
    owner: int | None = Field(
        default=None,
        ge=76561197960265729,
        le=76561202255233023,
        description=(
            "SteamID64 of an account, for only items it can buy. Steam sells a game's static backgrounds only to "
            "people who own the game. The account's game details have to be public, when they're private every such "
            "background is left out"
        ),
        examples=[None],
    )
    count: int = Field(default=6, ge=1, le=12, description="How many options to return", examples=[6])


class GeneratedProfile(BaseModel):
    """
    One generated profile.
    """

    background: Item | None = Field(default=None, description="Profile background")
    mini_profile: Item | None = Field(default=None, description="Mini-profile background")
    avatar: Item | None = Field(
        default=None, description="Animated avatar, null when none fits well enough or it wasn't asked for")
    frame: Item | None = Field(
        default=None, description="Avatar frame, null when none fits well enough or it wasn't asked for")
    avatar_from_background: bool = Field(
        default=False,
        description="True when the avatar is best cut from the background behind it, to upload as a custom avatar",
        examples=[False],
    )
    theme: str = Field(
        description=(
            "Theme that suits the background: one of Steam's free themes (default, summer, midnight, steel, cosmic or "
            "darkMode), or gameProfile for the colors of `game_profile`"
        ),
        examples=["midnight"],
    )
    game_profile: Item | None = Field(
        default=None, description="Game profile whose theme the profile uses, when `theme` is gameProfile")
    set: int | None = Field(
        description="App ID when every part comes from the same game or event, null for a mix", examples=[3331000])
    points: int = Field(description="What the parts and theme cost together in Steam points", examples=[9000])
    score: float = Field(description="How well the parts fit the request and each other, higher is better", examples=[19.4])


class GenerateResults(BaseModel):
    """
    Generated profiles, best first, each with a different background.
    """

    options: list[GeneratedProfile]
    understood: Understood | None = Field(
        default=None,
        description="What the words of the prompt said about the kind of profile, null when it was used as it is",
    )
    owned_games: int | None = Field(
        default=None,
        description="How many games `owner` owns, null without `owner` or when the account's game details are private",
    )


class Error(BaseModel):
    """
    An error response.
    """

    status_code: int = Field(examples=[404])
    detail: str = Field(examples=["Item not found"])
