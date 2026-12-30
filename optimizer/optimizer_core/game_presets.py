"""Curated executable presets for widely played Windows games."""

POPULAR_GAME_PRESET_VERSION = 1

# Keep this list limited to game executables. Shared runtimes (for example
# javaw.exe), launchers, crash reporters, and anti-cheat services are excluded
# because changing them could affect unrelated software or Windows itself.
POPULAR_GAME_PRESETS = {
    # Competitive shooters / battle royale / MOBA
    "cs2.exe": "P-CORE",
    "dota2.exe": "P-CORE",
    "VALORANT-Win64-Shipping.exe": "P-CORE",
    "League of Legends.exe": "P-CORE",
    "FortniteClient-Win64-Shipping.exe": "P-CORE",
    "TslGame.exe": "P-CORE",
    "r5apex.exe": "P-CORE",
    "Overwatch.exe": "P-CORE",
    "RainbowSix.exe": "P-CORE",
    "RainbowSix_Vulkan.exe": "P-CORE",
    "cod.exe": "P-CORE",
    "RocketLeague.exe": "P-CORE",
    "Marvel-Win64-Shipping.exe": "P-CORE",
    "DeadByDaylight-Win64-Shipping.exe": "P-CORE",
    "Discovery.exe": "P-CORE",  # THE FINALS
    "BrawlhallaGame.exe": "P-CORE",
    "destiny2.exe": "P-CORE",
    "helldivers2.exe": "P-CORE",

    # Open world / action / RPG
    "GTA5.exe": "P-CORE",
    "GTA5_Enhanced.exe": "P-CORE",
    "FiveM_GTAProcess.exe": "P-CORE",
    "RDR2.exe": "P-CORE",
    "Cyberpunk2077.exe": "P-CORE",
    "eldenring.exe": "P-CORE",
    "bg3.exe": "P-CORE",
    "bg3_dx11.exe": "P-CORE",
    "witcher3.exe": "P-CORE",
    "SkyrimSE.exe": "P-CORE",
    "Fallout4.exe": "P-CORE",
    "HogwartsLegacy.exe": "P-CORE",
    "MonsterHunterWilds.exe": "P-CORE",
    "MonsterHunterWorld.exe": "P-CORE",
    "MonsterHunterRise.exe": "P-CORE",
    "Palworld-Win64-Shipping.exe": "P-CORE",

    # Asian online / gacha / MMO
    "GenshinImpact.exe": "P-CORE",
    "YuanShen.exe": "P-CORE",
    "StarRail.exe": "P-CORE",
    "ZenlessZoneZero.exe": "P-CORE",
    "Client-Win64-Shipping.exe": "P-CORE",  # Wuthering Waves (the game itself)
    "Wuthering Waves.exe": "P-CORE",
    "NarakaBladepoint.exe": "P-CORE",
    "Warframe.x64.exe": "P-CORE",
    "ffxiv_dx11.exe": "P-CORE",
    "BlackDesert64.exe": "P-CORE",
    "LOSTARK.exe": "P-CORE",
    "NewWorld.exe": "P-CORE",
    "Wow.exe": "P-CORE",
    "WowClassic.exe": "P-CORE",
    "Diablo IV.exe": "P-CORE",
    "PathOfExile_x64.exe": "P-CORE",
    "PathOfExileSteam.exe": "P-CORE",
    "PathOfExile2.exe": "P-CORE",
    "PathOfExile2Steam.exe": "P-CORE",
    "aces.exe": "P-CORE",  # War Thunder

    # Survival / sandbox / crafting
    "RustClient.exe": "P-CORE",
    "DayZ_x64.exe": "P-CORE",
    "7DaysToDie.exe": "P-CORE",
    "ArkAscended.exe": "P-CORE",
    "ShooterGame.exe": "P-CORE",  # ARK: Survival Evolved
    "valheim.exe": "P-CORE",
    "Terraria.exe": "P-CORE",
    "ProjectZomboid64.exe": "P-CORE",
    "FactoryGame-Win64-Shipping.exe": "P-CORE",  # Satisfactory
    "enshrouded.exe": "P-CORE",
    "SonsOfTheForest.exe": "P-CORE",
    "RobloxPlayerBeta.exe": "P-CORE",
    "Minecraft.Windows.exe": "P-CORE",  # Bedrock Edition only

    # Strategy / simulation / management
    "eurotrucks2.exe": "P-CORE",
    "amtrucks.exe": "P-CORE",
    "FarmingSimulator2025Game.exe": "P-CORE",
    "TS4_x64.exe": "P-CORE",
    "CivilizationVI.exe": "P-CORE",
    "CivilizationVI_DX12.exe": "P-CORE",
    "AoE2DE_s.exe": "P-CORE",
    "hoi4.exe": "P-CORE",
    "stellaris.exe": "P-CORE",
    "Warhammer3.exe": "P-CORE",
    "factorio.exe": "P-CORE",
    "RimWorldWin64.exe": "P-CORE",
    "Cities2.exe": "P-CORE",

    # Co-op / indie / social
    "Stardew Valley.exe": "P-CORE",
    "GeometryDash.exe": "P-CORE",
    "isaac-ng.exe": "P-CORE",
    "PEAK.exe": "P-CORE",
    "REPO.exe": "P-CORE",
    "Among Us.exe": "P-CORE",
    "Lethal Company.exe": "P-CORE",
    "Phasmophobia.exe": "P-CORE",
    "FallGuys_client_game.exe": "P-CORE",
    "VRChat.exe": "P-CORE",

    # Sports / racing / fighting
    "FC24.exe": "P-CORE",
    "FC25.exe": "P-CORE",
    "FC26.exe": "P-CORE",
    "eFootball.exe": "P-CORE",
    "ForzaHorizon4.exe": "P-CORE",
    "ForzaHorizon5.exe": "P-CORE",
    "StreetFighter6.exe": "P-CORE",
    "TEKKEN 8.exe": "P-CORE",
}

# Shown instead of the file name when that does not say which game it is.
# Keys are lower case.
GAME_DISPLAY_NAMES = {
    "client-win64-shipping.exe": "Wuthering Waves",
}
