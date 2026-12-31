"""Who made what this app stands on. The names of the randomizer's staff, its thanks and the games' are those of the
credits that roll in SMZ3 itself (src/credits.asm of tewtal/alttp_sm_combo_randomizer_rom) and of samus.link's pages;
the others are who the projects' own pages and repositories name."""

DONATE = "https://www.paypal.com/donate/?hosted_button_id=6GRLLZUJ2FJ8E&source=qr"       # to who made the app

ZELDA = (
    "Hiroshi Yamauchi", "Shigeru Miyamoto", "Takashi Tezuka", "Kensuke Tanabe", "Yoichi Yamada", "Yasuhisa Yamamura",
    "Soichiro Tomita", "Takaya Imamura", "Masanao Arimoto", "Tsuyoshi Watanabe", "Toshihiko Nakago", "Yasunari Soejima",
    "Kazuaki Morita", "Tatsuo Nishiyama", "Yuichi Yamamoto", "Toshio Iwawaki", "Yoshihiro Nomoto", "Eiji Noto",
    "Shigehiro Kasamatsu", "Satoru Takahata", "Keizo Kato", "Koji Kondo", "Yasunari Nishida", "Yoshiaki Koizumi",
    "Takao Shimizu", "Yoichi Kotabe", "Hideki Fujii", "Daniel Owsen", "Yasuhiro Sakai", "Hiroyuki Yamada")
METROID = (
    "Makoto Kanoh", "Yoshi Sakamoto", "Tohru Ohsawa", "Masahiko Mashimo", "Hirofumi Matsuoka", "Kenji Imai",
    "Hiroyuki Kimura", "Tomoyoshi Yamane", "Hiroji Kiyotake", "Tomomi Yamane", "Kenji Yamamoto", "Minako Hamano",
    "Kenji Nakajima", "Yoshikazu Mori", "Isamu Kubota", "Mutsuru Matsumoto", "Yasuhiko Fuji", "Motomu Chikaraishi",
    "Kouichi Abe", "Katsuya Yamano", "Tsutomu Kaneshige", "Masafumi Sakashita", "Yasuo Inoue", "Mary Cocoma",
    "Yusuke Nakano", "Shinya Sano", "Noriyuki Sato", "Daniel Owsen", "Gumpei Yokoi")

# (a part's name, its colours, [(what they did, who)])
PARTS = (
    ("SMZ3-DS", "both", (
        ("App", "studleylemon"),
        ("Title art", "studleylemon"))),
    ("SMZ3 Randomizer", "both", (
        ("Main developer, and samus.link", "Total (tewtal, Thomas Backmark)"),
        ("Additional graphics", "Andrew, Natalie, qwertymodo, Artheau"),
        ("Additional contributors", "Lenophis, HalfARebel, Andy, SmolBig"),
        ("MSU-1 support", "MattEqualsCoder"),
        ("Custom Samus sprites", "Artheau"),
        ("Title screen", "qwertymodo"),
        ("Logic", "Lenophis, Osse101, Rushlight, TarThoron"),
        ("Maridia portal music fix", "NDIAZ"),
        ("Code", "RebelusQuo, TarThoron, GreyMario, PJBoy, DorkmasterFlek, kedNalatacId, jcbantuelle, ScorelessPine, "
                 "rclickenbrock, cassidoxa, CaptainDapper, dnevill, RobynG-0, TomFaulkner, wu4"))),
    ("Special thanks from SMZ3", "both", (
        ("", "WildAnaconda69, Alucard2004, Garrison, Ivan, Kekumanshoyu, Lexomatico"),
        ("", "All other beta testers"),
        ("", "metroidconstruction.com"),
        ("", "The Super Metroid SRL community"),
        ("", "The ALttP and ALttPR communities"))),
    ("Zelda Randomizer", "z", (
        ("A Link to the Past Randomizer (alttpr.com)", "Veetorp, KatDevsGames, Dessyreqt, Smallhacker, ChristosOwen"),
        ("Its game code, which SMZ3 uses", "KatDevsGames, cassidoxa, KevinCathcart, sporchia, spannerisms, qwertymodo, "
         "tcprescott, Zarby89, Myramong, JonHanon, Bonta0, ardnaxelarak, Catobat, Smallhacker, LLCoolDave, aerinon, wulfy83, "
         "compiling, CaitSith2, tewtal, kedNalatacId, Artheau, KrisDavie, SmolBig, MichaelWolverineStream, crossedstaves, "
         "kattothepast"),
        ("Copyright of that code", "Equilateral IT"))),
    ("Metroid Randomizer", "s", (
        ("Super Metroid Randomizer", "Total, Andrew, Dessyreqt, Leodox, Personitis"),
        ("Max ammo display", "Personitis"),
        ("With thanks, as on samus.link", "The VARIA Randomizer's developers"))),
    ("Sprites", "both", (
        ("Link's and Samus's sprites on samus.link", "Their authors, whom the game's own credits name"),)),
    ("Banana OS", "both", (
        ("Development", "JorreFog, jesussaves-ai, marlupatrocinio"),
        ("Translation", "Majirefy, Vladislav (LVD), Ruslan (Nestrahoff), Olympicus, HANHITSI, Pixelado Dev, "
                        "marlupatrocinio, Zhimiao"),
        ("Testing", "Duncan, Majirefy, Smizzle, nigel777, v"),
        ("UI and UX", "Numberjerry"),
        ("Where it started", "ROCKNIX and ROCKNIXDS"))),
    ("Emulation and tools", "both", (
        ("BananaSNES", "The Banana OS team, from Snes9x"),
        ("Snes9x", "Gary Henderson, Jerremy Koot, BearOso and the Snes9x team"),
        ("RetroArch and its shaders", "The libretro team and the shaders' authors"),
        ("Inter, the typeface", "Rasmus Andersson and the Inter project's authors"),
        ("SDL", "Sam Lantinga and contributors"))),
    ("The original games", "both", (ZELDA, METROID)))
LAST = ("SMZ3-DS is not affiliated with any of these fine people. "
        "Its maker is a major admirer of their work. "
        "Super Metroid and The Legend of Zelda: A Link to the Past are Nintendo's. SMZ3-DS is an unofficial fan project, "
        "not made or endorsed by Nintendo or samus.link. Thank you, everyone.")
