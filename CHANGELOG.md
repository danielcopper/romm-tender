# Changelog

## [1.0.0](https://github.com/danielcopper/romm-tender/compare/tender-v0.33.0...tender-v1.0.0) (2027-01-01)


### ⚠ BREAKING CHANGES

* **connection:** Tender requires RomM 5.3.0 or newer; older servers are refused at connect.

### Features

* **artwork:** choose each slot's image in an ARTWORK tab on the game page ([#2518](https://github.com/danielcopper/romm-tender/issues/2518)) ([5dcde7d](https://github.com/danielcopper/romm-tender/commit/5dcde7d893ecece2bcd3cd90583620fb71218c52)), refs [#2501](https://github.com/danielcopper/romm-tender/issues/2501)
* **artwork:** fill only a game page's empty artwork slots and record what SteamGridDB had ([#2392](https://github.com/danielcopper/romm-tender/issues/2392)) ([b0d7d1c](https://github.com/danielcopper/romm-tender/commit/b0d7d1c2f1d1934889b822ab8f65f49ff0ee6cef)), refs [#1766](https://github.com/danielcopper/romm-tender/issues/1766)
* **artwork:** give a shortcut its SteamGridDB icon once its ROM gains an id, and record the icon like the wide grid and the logo ([#2417](https://github.com/danielcopper/romm-tender/issues/2417)) ([baacc7e](https://github.com/danielcopper/romm-tender/commit/baacc7ee2d70a3f948f21e0c90eeea9e5413c51a))
* **artwork:** give every shortcut its SteamGridDB icon from a background job ([#2182](https://github.com/danielcopper/romm-tender/issues/2182)) ([f3ea3a1](https://github.com/danielcopper/romm-tender/commit/f3ea3a1eca0b242e714b06570867adf87beb1daa))
* **artwork:** give every shortcut its wide grid and logo from the shortcut artwork job ([#2401](https://github.com/danielcopper/romm-tender/issues/2401)) ([5a9101b](https://github.com/danielcopper/romm-tender/commit/5a9101b54dfe0f1abf1c0f130ecf3f484a22b970)), refs [#2295](https://github.com/danielcopper/romm-tender/issues/2295)
* **artwork:** keep an icon somebody set on the game page's first visit, and fetch the page's icon through the per-slot path ([#2424](https://github.com/danielcopper/romm-tender/issues/2424)) ([8c7ebf4](https://github.com/danielcopper/romm-tender/commit/8c7ebf450fa43a7589b5cddd587e4f61e74487f7))
* **artwork:** keep automatic artwork current and fall back to SteamGridDB for a missing cover ([#2532](https://github.com/danielcopper/romm-tender/issues/2532)) ([377f10c](https://github.com/danielcopper/romm-tender/commit/377f10cd5e66c31a43565e8a0ddd3981b4ef2ad8)), refs [#2522](https://github.com/danielcopper/romm-tender/issues/2522)
* **artwork:** record the hero and the user's choices, and recognise an image set in Steam ([#2499](https://github.com/danielcopper/romm-tender/issues/2499)) ([536065e](https://github.com/danielcopper/romm-tender/commit/536065e1495daf35c8321f20ff1ee648741ea060)), refs [#2497](https://github.com/danielcopper/romm-tender/issues/2497)
* **atlas:** run on emu-atlas 0.22.0 and name a RetroDECK not set up ([#2266](https://github.com/danielcopper/romm-tender/issues/2266)) ([7eb0a19](https://github.com/danielcopper/romm-tender/commit/7eb0a19365f9152983c674b6b8f32c31498d838a)), refs [#2265](https://github.com/danielcopper/romm-tender/issues/2265) [#2234](https://github.com/danielcopper/romm-tender/issues/2234)
* **atlas:** run on emu-atlas 0.29.0 and classify its new codes ([#2648](https://github.com/danielcopper/romm-tender/issues/2648)) ([e04c54e](https://github.com/danielcopper/romm-tender/commit/e04c54ee74400494ca82c7c73709a108da5a483b)), refs [#2644](https://github.com/danielcopper/romm-tender/issues/2644)
* **bios:** judge one-of BIOS groups by region on emu-atlas 0.21.0 ([#2172](https://github.com/danielcopper/romm-tender/issues/2172)) ([2da2b81](https://github.com/danielcopper/romm-tender/commit/2da2b81fee73549ff6083ab041d2472fbbf2ad09)), refs [#1912](https://github.com/danielcopper/romm-tender/issues/1912) [#2144](https://github.com/danielcopper/romm-tender/issues/2144)
* **bios:** keep downloaded BIOS files in Tender's firmware store and link them where each emulator looks ([#2519](https://github.com/danielcopper/romm-tender/issues/2519)) ([137e085](https://github.com/danielcopper/romm-tender/commit/137e085fd569d03af4ad6ae0bb213dea6d80aa97)), refs [#2191](https://github.com/danielcopper/romm-tender/issues/2191) [#1887](https://github.com/danielcopper/romm-tender/issues/1887) [#1835](https://github.com/danielcopper/romm-tender/issues/1835)
* **bios:** keep the firmware store per RomM platform folder ([#2754](https://github.com/danielcopper/romm-tender/issues/2754)) ([046a632](https://github.com/danielcopper/romm-tender/commit/046a6324bdf1e2e4771ec8c49e5c1b975134b5f8)), refs [#2734](https://github.com/danielcopper/romm-tender/issues/2734)
* **bios:** read the BIOS state of every platform the library lists ([#2475](https://github.com/danielcopper/romm-tender/issues/2475)) ([e516ca0](https://github.com/danielcopper/romm-tender/commit/e516ca0b287305fe15fa669a426a0b6e23961bd8)), refs [#2456](https://github.com/danielcopper/romm-tender/issues/2456)
* **boot:** report every start-up miss in the log and on Main, and ask after Steam's internals ([#2749](https://github.com/danielcopper/romm-tender/issues/2749)) ([63c4f11](https://github.com/danielcopper/romm-tender/commit/63c4f115c4877d65394720c49f1e5c83a7b3fd63)), refs [#2455](https://github.com/danielcopper/romm-tender/issues/2455)
* **cleanup:** the cleanup dialog says per game and per version what a cleanup would do ([#2473](https://github.com/danielcopper/romm-tender/issues/2473)) ([ecb0967](https://github.com/danielcopper/romm-tender/commit/ecb09670cce6306208719c7f10314728f301e95b)), refs [#2432](https://github.com/danielcopper/romm-tender/issues/2432)
* **collections:** name standard collections without a suffix under by_label ([#2033](https://github.com/danielcopper/romm-tender/issues/2033)) ([49d2892](https://github.com/danielcopper/romm-tender/commit/49d2892400c18190ad7e498e1ae976c5f3929d97)), refs [#1833](https://github.com/danielcopper/romm-tender/issues/1833)
* **connection:** require RomM 5.3.0 ([#2006](https://github.com/danielcopper/romm-tender/issues/2006)) ([c3b93f0](https://github.com/danielcopper/romm-tender/commit/c3b93f0d086038748f84aa1c42cb3fc86d04925d))
* **dev:** install the release tarball on a remote target with install --target ([#2856](https://github.com/danielcopper/romm-tender/issues/2856)) ([578a6f4](https://github.com/danielcopper/romm-tender/commit/578a6f44e6eb5b579a9ba25a01afe8c44267c401)), refs [#2847](https://github.com/danielcopper/romm-tender/issues/2847)
* **dev:** run the dev tasks on a remote target with --target ([#2854](https://github.com/danielcopper/romm-tender/issues/2854)) ([e64be19](https://github.com/danielcopper/romm-tender/commit/e64be19a353c7f49a3f2da9f57103ca03a927b04)), refs [#2846](https://github.com/danielcopper/romm-tender/issues/2846)
* **dev:** set up a remote dev target with setup:remote-target ([#2849](https://github.com/danielcopper/romm-tender/issues/2849)) ([2102d42](https://github.com/danielcopper/romm-tender/commit/2102d42789977e4718e54988737dd9e7fe35e516)), refs [#2845](https://github.com/danielcopper/romm-tender/issues/2845)
* **downloads:** fetch only a game's own files from RomM ([#2741](https://github.com/danielcopper/romm-tender/issues/2741)) ([99864e5](https://github.com/danielcopper/romm-tender/commit/99864e5912cd4ff3250dad8d0859954e3bee6444)), refs [#2732](https://github.com/danielcopper/romm-tender/issues/2732)
* **downloads:** unpack a single zip that holds a disc image ([#2480](https://github.com/danielcopper/romm-tender/issues/2480)) ([2f13843](https://github.com/danielcopper/romm-tender/commit/2f13843eeb95479784455052d10ea86de9c3cf8e)), refs [#910](https://github.com/danielcopper/romm-tender/issues/910)
* **emulators:** vendor a zstd codec for the resolver where the system Python has none ([#2310](https://github.com/danielcopper/romm-tender/issues/2310)) ([129409e](https://github.com/danielcopper/romm-tender/commit/129409e0ef9984fb727613d1c579543f2e02a9a4)), refs [#1848](https://github.com/danielcopper/romm-tender/issues/1848)
* **folder:** give Tender its own folder, at a place the user chooses ([#2487](https://github.com/danielcopper/romm-tender/issues/2487)) ([b4057f1](https://github.com/danielcopper/romm-tender/commit/b4057f14971fe71bf9b13f926503fe31307226e0)), refs [#2385](https://github.com/danielcopper/romm-tender/issues/2385)
* **frontend:** the panel runs without Decky Loader ([#1932](https://github.com/danielcopper/romm-tender/issues/1932)) ([6f71fda](https://github.com/danielcopper/romm-tender/commit/6f71fda7a96ab9097fc4e7e9ff8ae36aaa56b9f3)), refs [#1899](https://github.com/danielcopper/romm-tender/issues/1899)
* **game-page:** lay out the BIOS tab in two columns with the platform page's table ([#2540](https://github.com/danielcopper/romm-tender/issues/2540)) ([79571c3](https://github.com/danielcopper/romm-tender/commit/79571c301f0909153f4c933c50e1c5922fb572fc)), refs [#2531](https://github.com/danielcopper/romm-tender/issues/2531) [#2429](https://github.com/danielcopper/romm-tender/issues/2429)
* **game-page:** make the game page's tabs Steam's own, with L1 and R1 ([#2555](https://github.com/danielcopper/romm-tender/issues/2555)) ([cb3d713](https://github.com/danielcopper/romm-tender/commit/cb3d713b6ce72908ba06c152c326d3a8c0fdde90)), refs [#2421](https://github.com/danielcopper/romm-tender/issues/2421)
* **game-page:** show the BIOS tab from the moment the game page opens ([#2537](https://github.com/danielcopper/romm-tender/issues/2537)) ([363813e](https://github.com/danielcopper/romm-tender/commit/363813e77f0fbee73265f1642cbee67efe5f3b7a)), refs [#2529](https://github.com/danielcopper/romm-tender/issues/2529)
* **gamepage:** put Tender's section on Steam's game page through a seam of its own ([#1968](https://github.com/danielcopper/romm-tender/issues/1968)) ([449a943](https://github.com/danielcopper/romm-tender/commit/449a9430e6badd4ffe748354435ab6053b32b453)), refs [#1944](https://github.com/danielcopper/romm-tender/issues/1944)
* **host:** serve the backend over a loopback HTTP and WebSocket server ([#1920](https://github.com/danielcopper/romm-tender/issues/1920)) ([6e47c53](https://github.com/danielcopper/romm-tender/commit/6e47c53aa571371f7b8a89ca59033f3cacd6f402)), refs [#1898](https://github.com/danielcopper/romm-tender/issues/1898)
* **inject:** reload steam's js context when an earlier backend's panel is still loaded ([#2038](https://github.com/danielcopper/romm-tender/issues/2038)) ([8f53704](https://github.com/danielcopper/romm-tender/commit/8f53704872061eb5b5a2dbb6dd7c4d59da4830e8)), refs [#2009](https://github.com/danielcopper/romm-tender/issues/2009)
* **inject:** the backend loads the panel into Steam itself ([#1937](https://github.com/danielcopper/romm-tender/issues/1937)) ([7558291](https://github.com/danielcopper/romm-tender/commit/75582916dcb87831388b7acf49cd382948a37d9b)), refs [#1900](https://github.com/danielcopper/romm-tender/issues/1900)
* **install:** one-line installer, user unit, XDG layout ([#1969](https://github.com/danielcopper/romm-tender/issues/1969)) ([73d7771](https://github.com/danielcopper/romm-tender/commit/73d7771770c69ea87845d9062be6800c2b8dcf17)), refs [#1902](https://github.com/danielcopper/romm-tender/issues/1902)
* **install:** run on Python 3.12, for Ubuntu 24.04 LTS and Linux Mint 22 ([#2471](https://github.com/danielcopper/romm-tender/issues/2471)) ([7589175](https://github.com/danielcopper/romm-tender/commit/7589175a7c58b3a76721b738978c16595b924a11)), refs [#2467](https://github.com/danielcopper/romm-tender/issues/2467)
* **install:** try the new version before anything is stopped ([#2138](https://github.com/danielcopper/romm-tender/issues/2138)) ([c4856b2](https://github.com/danielcopper/romm-tender/commit/c4856b2bdd773f4c1b7fd228f8d2219d89a528a3)), refs [#2126](https://github.com/danielcopper/romm-tender/issues/2126)
* **install:** update an existing install and roll back when the new version does not answer ([#2075](https://github.com/danielcopper/romm-tender/issues/2075)) ([3b5bd4b](https://github.com/danielcopper/romm-tender/commit/3b5bd4b59ec32f298f81106a1f232073e68c6ad7)), refs [#2011](https://github.com/danielcopper/romm-tender/issues/2011)
* **launch:** never start a game through a switched-off emulator source ([#2317](https://github.com/danielcopper/romm-tender/issues/2317)) ([2b13f84](https://github.com/danielcopper/romm-tender/commit/2b13f84a14438e30ea425af0626d8af852a6316a)), refs [#2269](https://github.com/danielcopper/romm-tender/issues/2269)
* **launch:** run on emu-atlas 0.32.0 and say every launch reason it states ([#2680](https://github.com/danielcopper/romm-tender/issues/2680)) ([ca1be3e](https://github.com/danielcopper/romm-tender/commit/ca1be3e320637b83b90bfff9e5cd1697fcce79ae)), refs [#2672](https://github.com/danielcopper/romm-tender/issues/2672)
* **launch:** run on emu-atlas 0.34.0 and say what a disc file opens ([#2707](https://github.com/danielcopper/romm-tender/issues/2707)) ([c17e12e](https://github.com/danielcopper/romm-tender/commit/c17e12e61b9ca35f35022520b91a2dc0f9a4f95e)), refs [#2698](https://github.com/danielcopper/romm-tender/issues/2698)
* **launch:** say whether a game starts as the resolver answers, and name a PS3 folder as ES-DE scans it ([#2670](https://github.com/danielcopper/romm-tender/issues/2670)) ([a96b08d](https://github.com/danielcopper/romm-tender/commit/a96b08d15a85ba86bbfd81498860165f2a417d1f)), refs [#2612](https://github.com/danielcopper/romm-tender/issues/2612)
* **launch:** start every game with the resolver's command, handed to the launcher for one start ([#2716](https://github.com/danielcopper/romm-tender/issues/2716)) ([cf7da14](https://github.com/danielcopper/romm-tender/commit/cf7da14c5cda48e1b70de2813e637e267ab7d62a)), refs [#2708](https://github.com/danielcopper/romm-tender/issues/2708)
* **launch:** stop a running game through the process tree steam started for it ([#2693](https://github.com/danielcopper/romm-tender/issues/2693)) ([7403753](https://github.com/danielcopper/romm-tender/commit/7403753ecc0860049f8e578c966e375b5c1e38e3)), refs [#2690](https://github.com/danielcopper/romm-tender/issues/2690)
* **library:** a shortcut whose version is gone from RomM stays bound to it, and its game page says so ([#2428](https://github.com/danielcopper/romm-tender/issues/2428)) ([dde144f](https://github.com/danielcopper/romm-tender/commit/dde144f8da1fb06c91358e159cf2ff675a7bd23f)), refs [#2407](https://github.com/danielcopper/romm-tender/issues/2407)
* **library:** bound uninstall and cleanup by the library ([#2910](https://github.com/danielcopper/romm-tender/issues/2910)) ([f46b6c6](https://github.com/danielcopper/romm-tender/commit/f46b6c64a19a49bc16fa0aef8a5cd18fb31c4b3d)), refs [#2736](https://github.com/danielcopper/romm-tender/issues/2736)
* **library:** forward each collection's in-Steam count and owner name ([#1994](https://github.com/danielcopper/romm-tender/issues/1994)) ([25001f4](https://github.com/danielcopper/romm-tender/commit/25001f489550d92d06c0c23caef241204f9653dc)), refs [#1833](https://github.com/danielcopper/romm-tender/issues/1833)
* **library:** record an install's origin and Tender folder ([#2897](https://github.com/danielcopper/romm-tender/issues/2897)) ([b67dfdd](https://github.com/danielcopper/romm-tender/commit/b67dfdd8900bd788d3d67ba3b539ecdc059d567f)), refs [#2735](https://github.com/danielcopper/romm-tender/issues/2735)
* **library:** sync, skip and remove per RomM platform by its fs_slug ([#2804](https://github.com/danielcopper/romm-tender/issues/2804)) ([f694cf0](https://github.com/danielcopper/romm-tender/commit/f694cf0cfce9b0dd0d6ac6d4740e9e072b3a521d)), refs [#2796](https://github.com/danielcopper/romm-tender/issues/2796)
* **platforms:** ask the platform question with RomM's slug and folder on emu-atlas 0.35.0 ([#2869](https://github.com/danielcopper/romm-tender/issues/2869)) ([3a00d99](https://github.com/danielcopper/romm-tender/commit/3a00d99804f0f9ab305428d568c6387a956e77fc)), refs [#2751](https://github.com/danielcopper/romm-tender/issues/2751)
* **platforms:** keep every identifier RomM publishes for a platform ([#2795](https://github.com/danielcopper/romm-tender/issues/2795)) ([e4fa543](https://github.com/danielcopper/romm-tender/commit/e4fa543a6f7e5d1bcdac4370cae191d2ea257656)), refs [#2750](https://github.com/danielcopper/romm-tender/issues/2750)
* **platforms:** key the Platforms tab and per-platform choices by fs_slug ([#2815](https://github.com/danielcopper/romm-tender/issues/2815)) ([4221a20](https://github.com/danielcopper/romm-tender/commit/4221a2097192e49b10d2a04b5cdbb5069b4ceb8b)), refs [#2797](https://github.com/danielcopper/romm-tender/issues/2797)
* **prune:** load the cleanup list by itself and send its text whole ([#2261](https://github.com/danielcopper/romm-tender/issues/2261)) ([b43c75f](https://github.com/danielcopper/romm-tender/commit/b43c75f15479dc39e097cc3c4c68aeacd36ed0f0))
* **qam:** a setting for whether Tender's Quick Access entry sits above or below Decky's ([#2324](https://github.com/danielcopper/romm-tender/issues/2324)) ([9726857](https://github.com/danielcopper/romm-tender/commit/9726857a8116b458a9c6eb1849dd80364f5958e0)), refs [#2194](https://github.com/danielcopper/romm-tender/issues/2194)
* **qam:** list the collection kinds with their collections beside them ([#2002](https://github.com/danielcopper/romm-tender/issues/2002)) ([d47ef68](https://github.com/danielcopper/romm-tender/commit/d47ef683ab3193daa7aee44641feaca9218dbe4f)), refs [#1833](https://github.com/danielcopper/romm-tender/issues/1833) [#1020](https://github.com/danielcopper/romm-tender/issues/1020)
* **qam:** make Data Management an inventory of what this device holds ([#1977](https://github.com/danielcopper/romm-tender/issues/1977)) ([1098819](https://github.com/danielcopper/romm-tender/commit/1098819d4793d146fdd762c48f80635f63244269)), refs [#1817](https://github.com/danielcopper/romm-tender/issues/1817)
* **qam:** mount Tender's panel behind its own Quick Access entry ([#1946](https://github.com/danielcopper/romm-tender/issues/1946)) ([6af1586](https://github.com/danielcopper/romm-tender/commit/6af1586124ebc3a38733cceb6b7913dbf50ebef2)), refs [#1942](https://github.com/danielcopper/romm-tender/issues/1942)
* **qam:** redraw the removed-games review so its controls are within reach ([#1986](https://github.com/danielcopper/romm-tender/issues/1986)) ([ec9fef7](https://github.com/danielcopper/romm-tender/commit/ec9fef784decb2243021f7f8d39568b9318c7f0e)), refs [#1817](https://github.com/danielcopper/romm-tender/issues/1817)
* **release:** the tarball and its checksum ship with every release ([#1975](https://github.com/danielcopper/romm-tender/issues/1975)) ([9ff3c06](https://github.com/danielcopper/romm-tender/commit/9ff3c064688f19100222e6c73ffd8133f87b9d17)), refs [#1904](https://github.com/danielcopper/romm-tender/issues/1904)
* **saves:** run on emu-atlas 0.26.0 and pass each save file's size_fixed to gavel ([#2554](https://github.com/danielcopper/romm-tender/issues/2554)) ([00056b8](https://github.com/danielcopper/romm-tender/commit/00056b8ca7000c5129718286a90aa5c8772e2f20)), refs [#2538](https://github.com/danielcopper/romm-tender/issues/2538)
* **saves:** run on emu-atlas 0.28.0 and drop Tender's own merge of save claims ([#2571](https://github.com/danielcopper/romm-tender/issues/2571)) ([12d543d](https://github.com/danielcopper/romm-tender/commit/12d543d2c5ae43caa3fc880fa3959ea0a6681dbd)), refs [#2565](https://github.com/danielcopper/romm-tender/issues/2565)
* **saves:** say on each game's saves tab whether its saves sync ([#2681](https://github.com/danielcopper/romm-tender/issues/2681)) ([9a49f04](https://github.com/danielcopper/romm-tender/commit/9a49f047a1193f3f717122d4cd5211608d73f79f)), refs [#2149](https://github.com/danielcopper/romm-tender/issues/2149)
* **saves:** show the saves tab with save sync off and start without the slot setup ([#2691](https://github.com/danielcopper/romm-tender/issues/2691)) ([20f9e56](https://github.com/danielcopper/romm-tender/commit/20f9e560f8d6f81b6f4723dab80eed89d604ff81)), refs [#2527](https://github.com/danielcopper/romm-tender/issues/2527)
* **saves:** take the save directory from the resolver and follow it when it moves ([#2005](https://github.com/danielcopper/romm-tender/issues/2005)) ([89ea4ed](https://github.com/danielcopper/romm-tender/commit/89ea4ed0150be5b6d1aec18004b73d50ca80d9d1)), refs [#1660](https://github.com/danielcopper/romm-tender/issues/1660) [#1811](https://github.com/danielcopper/romm-tender/issues/1811)
* **saves:** update to romm-gavel 2.0.0 — adopt identical saves without a transfer, guard truncated saves by content size ([#2535](https://github.com/danielcopper/romm-tender/issues/2535)) ([20e97d0](https://github.com/danielcopper/romm-tender/commit/20e97d0dc9b9a171bef5a25c305b4803d9e5c8cb)), refs [#2525](https://github.com/danielcopper/romm-tender/issues/2525)
* **settings:** show an update as one block in Settings › Updates, and let Check now ask whatever the switch says ([#2142](https://github.com/danielcopper/romm-tender/issues/2142)) ([5c504e3](https://github.com/danielcopper/romm-tender/commit/5c504e384bd0718d6ac1ee59ffd7f2e0fb26195b)), refs [#2123](https://github.com/danielcopper/romm-tender/issues/2123)
* **settings:** switch platforms on and off by fs_slug ([#2826](https://github.com/danielcopper/romm-tender/issues/2826)) ([6da538f](https://github.com/danielcopper/romm-tender/commit/6da538fb07ec8c92e316b168657627bef0a69fb5)), refs [#2798](https://github.com/danielcopper/romm-tender/issues/2798)
* **start:** start a PS3 game kept as a folder with the folder the resolver names ([#2880](https://github.com/danielcopper/romm-tender/issues/2880)) ([b7540b6](https://github.com/danielcopper/romm-tender/commit/b7540b638e68e1d058c73cc8a65ea67b1e9c41f1)), refs [#2221](https://github.com/danielcopper/romm-tender/issues/2221)
* **sync:** predict a collection unit's skip in the run plan ([#2705](https://github.com/danielcopper/romm-tender/issues/2705)) ([738297c](https://github.com/danielcopper/romm-tender/commit/738297c368fb42514d58d5f42891a85ce41252fb)), refs [#2623](https://github.com/danielcopper/romm-tender/issues/2623)
* **toasts:** raise toasts through Steam's own notification store ([#1953](https://github.com/danielcopper/romm-tender/issues/1953)) ([259aa99](https://github.com/danielcopper/romm-tender/commit/259aa99d8807f68bd5d7f95c91bc7bd98571300d)), refs [#1943](https://github.com/danielcopper/romm-tender/issues/1943)
* **ui:** the fallback page can install the update that repairs it ([#2451](https://github.com/danielcopper/romm-tender/issues/2451)) ([a2331c1](https://github.com/danielcopper/romm-tender/commit/a2331c1423b906dd80edb17d6af6f198028c073a)), refs [#2437](https://github.com/danielcopper/romm-tender/issues/2437)
* **update:** announce a newer release with a toast and three dots ([#2180](https://github.com/danielcopper/romm-tender/issues/2180)) ([46ef739](https://github.com/danielcopper/romm-tender/commit/46ef739f79272bf2577c8e52d2ee9e5800293356)), refs [#2125](https://github.com/danielcopper/romm-tender/issues/2125)
* **update:** check for a newer release and show it in the panel ([#2028](https://github.com/danielcopper/romm-tender/issues/2028)) ([c53ad5a](https://github.com/danielcopper/romm-tender/commit/c53ad5ab13176d901899e9d010098a668a4c40bc)), refs [#2010](https://github.com/danielcopper/romm-tender/issues/2010)
* **update:** install the offered release from Settings › Updates, and check for one while running ([#2127](https://github.com/danielcopper/romm-tender/issues/2127)) ([a917ecb](https://github.com/danielcopper/romm-tender/commit/a917ecb2a0091a9be30f00c2ecb13807db9c6f38)), refs [#2012](https://github.com/danielcopper/romm-tender/issues/2012)
* **update:** notify a failed update and show what its installer said ([#2161](https://github.com/danielcopper/romm-tender/issues/2161)) ([5dacf4e](https://github.com/danielcopper/romm-tender/commit/5dacf4e6ba01f218e4e5af4d4bdaeea3b9c8579b)), refs [#2128](https://github.com/danielcopper/romm-tender/issues/2128)
* **update:** tell the user what the last update did, and count a release only with its checksum file ([#2110](https://github.com/danielcopper/romm-tender/issues/2110)) ([fb3b8b9](https://github.com/danielcopper/romm-tender/commit/fb3b8b95d429e52a74bc5d3d75a7e6ce3dfc7dad))


### Bug Fixes

* **adoption:** use these files keeps the file another version is recorded at ([#2410](https://github.com/danielcopper/romm-tender/issues/2410)) ([fb6a65f](https://github.com/danielcopper/romm-tender/commit/fb6a65f7f14fd60e60bb26355d088ecceffcfd84)), refs [#2408](https://github.com/danielcopper/romm-tender/issues/2408)
* **artwork:** a SteamGridDB key can be removed, Refresh Artwork downloads anew, and a refusal says what it is ([#2412](https://github.com/danielcopper/romm-tender/issues/2412)) ([1d889e2](https://github.com/danielcopper/romm-tender/commit/1d889e2e2e8a57dd7369e1f85be0bd7b0f6b8dfa)), refs [#1044](https://github.com/danielcopper/romm-tender/issues/1044)
* **artwork:** the IGDB lookup for a SteamGridDB id never resolves, and the guide does not say how RomM provides the id ([#2402](https://github.com/danielcopper/romm-tender/issues/2402)) ([7312191](https://github.com/danielcopper/romm-tender/commit/7312191e64bd21389efb7d98124b3101fc14611b)), refs [#2336](https://github.com/danielcopper/romm-tender/issues/2336)
* **atlas:** close the gaps the review of the RetroDECK folder work found ([#2289](https://github.com/danielcopper/romm-tender/issues/2289)) ([df305e5](https://github.com/danielcopper/romm-tender/commit/df305e59ab83b09abfdba50074eab21e823d2a01)), refs [#2285](https://github.com/danielcopper/romm-tender/issues/2285)
* **atlas:** use no root folder the resolver only assumed ([#2359](https://github.com/danielcopper/romm-tender/issues/2359)) ([5af4649](https://github.com/danielcopper/romm-tender/commit/5af46494d66d1bcc0e81296fd1db77193651bd32)), refs [#2294](https://github.com/danielcopper/romm-tender/issues/2294)
* **backend:** close the gaps the epic [#2023](https://github.com/danielcopper/romm-tender/issues/2023) fit audit found ([#2345](https://github.com/danielcopper/romm-tender/issues/2345)) ([a030be2](https://github.com/danielcopper/romm-tender/commit/a030be25ab9526819d43bda821e25d52a98974b6)), refs [#2337](https://github.com/danielcopper/romm-tender/issues/2337)
* **bios:** put the legend under the left column on a game's BIOS tab ([#2598](https://github.com/danielcopper/romm-tender/issues/2598)) ([0063271](https://github.com/danielcopper/romm-tender/commit/0063271eba30afc188b8b9684ae1fc142a65a284))
* **bios:** take a library firmware file's platform from RomM's platform_id ([#2503](https://github.com/danielcopper/romm-tender/issues/2503)) ([cfb7418](https://github.com/danielcopper/romm-tender/commit/cfb7418eef7e1bd8e80b2226f93f6a342ebe76ce)), refs [#2187](https://github.com/danielcopper/romm-tender/issues/2187) [#1872](https://github.com/danielcopper/romm-tender/issues/1872)
* **bios:** take the BIOS verdict from the resolver, per launching emulator and per file ([#2457](https://github.com/danielcopper/romm-tender/issues/2457)) ([710448f](https://github.com/danielcopper/romm-tender/commit/710448f77eea2774e9216a4f7c1e817e204da801)), refs [#2190](https://github.com/danielcopper/romm-tender/issues/2190) [#1883](https://github.com/danielcopper/romm-tender/issues/1883) [#1803](https://github.com/danielcopper/romm-tender/issues/1803)
* call Tender by its name, not a plugin, in everything a user reads ([#2245](https://github.com/danielcopper/romm-tender/issues/2245)) ([c705f15](https://github.com/danielcopper/romm-tender/commit/c705f157c5a840dc0d40a6b61b8f18aef7fdb32c))
* **ci:** let release-please's version bump past the docs check ([#1927](https://github.com/danielcopper/romm-tender/issues/1927)) ([f541941](https://github.com/danielcopper/romm-tender/commit/f541941a698aa71dcb94aceb95320b3128771176))
* **ci:** make the aggregate field-assignment check see every aggregate, by field name ([#2597](https://github.com/danielcopper/romm-tender/issues/2597)) ([a0c163c](https://github.com/danielcopper/romm-tender/commit/a0c163c5e5134bfa7fc6da74fb2775146b4a2a3c)), refs [#2593](https://github.com/danielcopper/romm-tender/issues/2593)
* **cleanup:** the cleanup's list shows a game gone from RomM that the library reached through a collection, or whose platform RomM no longer lists ([#2445](https://github.com/danielcopper/romm-tender/issues/2445)) ([4976507](https://github.com/danielcopper/romm-tender/commit/497650717544855fece8098d3a488b81d3164950)), refs [#2431](https://github.com/danielcopper/romm-tender/issues/2431)
* **deps:** update dependency @decky/ui to v4.13.0 ([#2462](https://github.com/danielcopper/romm-tender/issues/2462)) ([22e4682](https://github.com/danielcopper/romm-tender/commit/22e468265ef996d8ee8cbe89a49999a6746b46bf))
* **deps:** update dependency @decky/ui to v4.15.1 ([#2483](https://github.com/danielcopper/romm-tender/issues/2483)) ([d8cc64b](https://github.com/danielcopper/romm-tender/commit/d8cc64bedf47fc476e584f0c4b0506c0110d4eba))
* **deps:** update dependency @decky/ui to v4.16.0 ([#2546](https://github.com/danielcopper/romm-tender/issues/2546)) ([f87b2c0](https://github.com/danielcopper/romm-tender/commit/f87b2c0b6c2c6f9f3f25b269b3c2ea13924a284e))
* **deps:** update dependency @decky/ui to v4.16.5 ([#2740](https://github.com/danielcopper/romm-tender/issues/2740)) ([a856021](https://github.com/danielcopper/romm-tender/commit/a856021246f67205baca14b481a03138504426eb))
* **downloads:** download a platform with several systems into the one 0.33.1 used ([#2948](https://github.com/danielcopper/romm-tender/issues/2948)) ([f0d5537](https://github.com/danielcopper/romm-tender/commit/f0d55373d079ca11ecbb13c5f11f53e943ecc9cd)), refs [#2938](https://github.com/danielcopper/romm-tender/issues/2938)
* **downloads:** leave an ended download alone when a late callback lands ([#2062](https://github.com/danielcopper/romm-tender/issues/2062)) ([f1787c7](https://github.com/danielcopper/romm-tender/commit/f1787c796d831be172988d3f57b7fb9c3bfcb589)), refs [#2060](https://github.com/danielcopper/romm-tender/issues/2060)
* **downloads:** remove only Tender's own leftover partial files at start ([#2944](https://github.com/danielcopper/romm-tender/issues/2944)) ([68aa566](https://github.com/danielcopper/romm-tender/commit/68aa566da3cd873805a2227afc2173ec0ac620e4)), refs [#1022](https://github.com/danielcopper/romm-tender/issues/1022)
* **downloads:** show the platform's name in the download queue, not its slug ([#2589](https://github.com/danielcopper/romm-tender/issues/2589)) ([ea96eb6](https://github.com/danielcopper/romm-tender/commit/ea96eb6d021a75d33ac2f28e64a2879d3fa36a03)), refs [#2573](https://github.com/danielcopper/romm-tender/issues/2573)
* four small fixes to the game page, the platforms pane and the RomM URL window ([#2651](https://github.com/danielcopper/romm-tender/issues/2651)) ([0698a10](https://github.com/danielcopper/romm-tender/commit/0698a106a9590f761d09cbd53494588e8da9ac17)), refs [#2523](https://github.com/danielcopper/romm-tender/issues/2523) [#2528](https://github.com/danielcopper/romm-tender/issues/2528) [#2470](https://github.com/danielcopper/romm-tender/issues/2470) [#2448](https://github.com/danielcopper/romm-tender/issues/2448)
* **frontend:** keep steam global stubs off the window type ([#2547](https://github.com/danielcopper/romm-tender/issues/2547)) ([c418e4a](https://github.com/danielcopper/romm-tender/commit/c418e4acf7350b76c14b31c658c50a3ebae2567f))
* **frontend:** word new slot's not-installed refusal and keep replace rows ([#2534](https://github.com/danielcopper/romm-tender/issues/2534)) ([95a0fc1](https://github.com/danielcopper/romm-tender/commit/95a0fc1fe456ce817be759eef8639755eb74ac5a)), refs [#2530](https://github.com/danielcopper/romm-tender/issues/2530)
* gzip on JSON reads, refuse a conflict without a save id, count each BIOS file once ([#2059](https://github.com/danielcopper/romm-tender/issues/2059)) ([7f3e649](https://github.com/danielcopper/romm-tender/commit/7f3e6499e42c12f68cdeee8f7c8dd714f9ec677c)), refs [#403](https://github.com/danielcopper/romm-tender/issues/403) [#1728](https://github.com/danielcopper/romm-tender/issues/1728) [#1762](https://github.com/danielcopper/romm-tender/issues/1762)
* **host:** close the sockets a stop and a lost debugger link leave open ([#2806](https://github.com/danielcopper/romm-tender/issues/2806)) ([45a344b](https://github.com/danielcopper/romm-tender/commit/45a344b721cc94089d1981824b61bbcaf957a22d))
* **host:** tell a stranded panel so, instead of failing quietly ([#2291](https://github.com/danielcopper/romm-tender/issues/2291)) ([55c07f7](https://github.com/danielcopper/romm-tender/commit/55c07f7aa9cda1faca9d1680d44c787a8aeb6c51))
* **host:** unmask a websocket payload in one pass instead of per byte ([#2020](https://github.com/danielcopper/romm-tender/issues/2020)) ([a75eab8](https://github.com/danielcopper/romm-tender/commit/a75eab8261f6a5e40057367ae7804a16627d2495))
* **inject:** call the globals installer before loading the panel ([#1965](https://github.com/danielcopper/romm-tender/issues/1965)) ([1c85d2c](https://github.com/danielcopper/romm-tender/commit/1c85d2c94602a8518d0e69f2649f198f327b62e8)), refs [#1958](https://github.com/danielcopper/romm-tender/issues/1958) [#1964](https://github.com/danielcopper/romm-tender/issues/1964)
* **inject:** load the panel into Steam's ES module client ([#2945](https://github.com/danielcopper/romm-tender/issues/2945)) ([cd78bb2](https://github.com/danielcopper/romm-tender/commit/cd78bb2a3422a4b89816ce6e277fb3c8808df6c8)), refs [#2931](https://github.com/danielcopper/romm-tender/issues/2931)
* **installs:** show a missing download instead of forgetting it ([#2252](https://github.com/danielcopper/romm-tender/issues/2252)) ([fcbc26a](https://github.com/danielcopper/romm-tender/commit/fcbc26aa818bb567197400ff25a3873046d787a3)), refs [#2242](https://github.com/danielcopper/romm-tender/issues/2242)
* **install:** the piped run mislays the greeter and the rows, and a backend outside the service goes unnoticed ([#1980](https://github.com/danielcopper/romm-tender/issues/1980)) ([abda748](https://github.com/danielcopper/romm-tender/commit/abda748d9d9c6062e73b168651d99a2e57951734)), refs [#1976](https://github.com/danielcopper/romm-tender/issues/1976)
* **launch:** end a launch check that gets no answer in the fallback dialog ([#2198](https://github.com/danielcopper/romm-tender/issues/2198)) ([8aafd87](https://github.com/danielcopper/romm-tender/commit/8aafd87dae0ef96bdbf90a9102616c2d8ff5d327)), refs [#2173](https://github.com/danielcopper/romm-tender/issues/2173)
* **launch:** gate the starts the launch watcher catches by the game ID Steam reports ([#2157](https://github.com/danielcopper/romm-tender/issues/2157)) ([fe9f4ba](https://github.com/danielcopper/romm-tender/commit/fe9f4ba74d87c97390f7938e0af5813afa794a02))
* **launch:** give a RetroDECK game the controller in Desktop Mode under Steam's 64-bit client ([#2706](https://github.com/danielcopper/romm-tender/issues/2706)) ([8e1359e](https://github.com/danielcopper/romm-tender/commit/8e1359e30001cb22f37409181123375a6105eeb7)), refs [#2695](https://github.com/danielcopper/romm-tender/issues/2695)
* **launch:** let an observed stop overrule Steam's running-app list ([#2171](https://github.com/danielcopper/romm-tender/issues/2171)) ([3cef99a](https://github.com/danielcopper/romm-tender/commit/3cef99a086d6891e949357e2bc690da46a288d79)), refs [#2167](https://github.com/danielcopper/romm-tender/issues/2167)
* **launch:** quote the ROM path for Steam's shell ([#2304](https://github.com/danielcopper/romm-tender/issues/2304)) ([3037e37](https://github.com/danielcopper/romm-tender/commit/3037e37e71b836d90c7842cb592a783253aec547)), refs [#2302](https://github.com/danielcopper/romm-tender/issues/2302)
* **launch:** start RetroDECK without its Wayland socket so Steam Input reaches the game in Desktop Mode ([#2277](https://github.com/danielcopper/romm-tender/issues/2277)) ([c78c3b1](https://github.com/danielcopper/romm-tender/commit/c78c3b19c2654b0902cdc0ccdd9d6594a181f241)), refs [#2270](https://github.com/danielcopper/romm-tender/issues/2270)
* **launch:** stop only the game, not the D-Bus proxy of its sandbox ([#2896](https://github.com/danielcopper/romm-tender/issues/2896)) ([1dd655b](https://github.com/danielcopper/romm-tender/commit/1dd655be99163c045af22ea1d967f89717c4cd32)), refs [#2895](https://github.com/danielcopper/romm-tender/issues/2895)
* **launch:** tell a running game by its display status, not by Steam's running list alone ([#2312](https://github.com/danielcopper/romm-tender/issues/2312)) ([91894bb](https://github.com/danielcopper/romm-tender/commit/91894bbaf353853014f65170631c82eee2a98dcf))
* **library:** a failed collection listing stops the run instead of reading as empty ([#2116](https://github.com/danielcopper/romm-tender/issues/2116)) ([57301b5](https://github.com/danielcopper/romm-tender/commit/57301b5d934227aa7f91972a23b0c9d12c09813b)), refs [#2112](https://github.com/danielcopper/romm-tender/issues/2112)
* **library:** a platform listing that is not a list stops the run instead of reading as empty ([#2120](https://github.com/danielcopper/romm-tender/issues/2120)) ([e902865](https://github.com/danielcopper/romm-tender/commit/e90286560d4dde10fbfe2c0664c30d307aa0e23d)), refs [#2118](https://github.com/danielcopper/romm-tender/issues/2118)
* **library:** drop the reachable_count fallback and say which syncs close the right &gt; left window ([#2083](https://github.com/danielcopper/romm-tender/issues/2083)) ([b47cd41](https://github.com/danielcopper/romm-tender/commit/b47cd41f110ba2f91f6eeb408dd4a0d9e0036940)), refs [#2079](https://github.com/danielcopper/romm-tender/issues/2079)
* **library:** full-fetch a platform holding a bound row its stamp's fetch did not return ([#2093](https://github.com/danielcopper/romm-tender/issues/2093)) ([064c1a6](https://github.com/danielcopper/romm-tender/commit/064c1a63ad38381016b648c268d40a8a83057264)), refs [#2084](https://github.com/danielcopper/romm-tender/issues/2084)
* **library:** keep a platform's stamp and revoke its skip when games it holds are unbound outside its apply ([#2108](https://github.com/danielcopper/romm-tender/issues/2108)) ([9232cfc](https://github.com/danielcopper/romm-tender/commit/9232cfc93d6a019261850b5c14b429bcc4841ba9)), refs [#2094](https://github.com/danielcopper/romm-tender/issues/2094)
* **library:** name a batch's failed BIOS files and re-read after a partial delete ([#2375](https://github.com/danielcopper/romm-tender/issues/2375)) ([242365b](https://github.com/danielcopper/romm-tender/commit/242365b9930f0a0741a301c864387ca84b027b55)), refs [#2362](https://github.com/danielcopper/romm-tender/issues/2362)
* **library:** put a refused platform sync write back to what is stored ([#2066](https://github.com/danielcopper/romm-tender/issues/2066)) ([c443d6d](https://github.com/danielcopper/romm-tender/commit/c443d6dd6f9c81790d5403ab22ed46af28b7d5c3)), refs [#2021](https://github.com/danielcopper/romm-tender/issues/2021)
* **library:** skip a collection by the platform skip's rules ([#2486](https://github.com/danielcopper/romm-tender/issues/2486)) ([e4510b3](https://github.com/danielcopper/romm-tender/commit/e4510b3e55b319e0a5d2e4d9e99966d38f553e0a)), refs [#2477](https://github.com/danielcopper/romm-tender/issues/2477)
* **library:** skip a platform only when its visible id set and its latest updated_at say nothing changed ([#2472](https://github.com/danielcopper/romm-tender/issues/2472)) ([1f8f713](https://github.com/danielcopper/romm-tender/commit/1f8f713bc058c695960f72b5f91976aedc85ab97)), refs [#2469](https://github.com/danielcopper/romm-tender/issues/2469)
* **library:** the stale removal deletes the stamp of a collection holding a game it unbinds ([#2114](https://github.com/danielcopper/romm-tender/issues/2114)) ([d636a86](https://github.com/danielcopper/romm-tender/commit/d636a866515b294568247ac012db6e018127e41f)), refs [#2106](https://github.com/danielcopper/romm-tender/issues/2106)
* **library:** with platform groups on, the preview keeps the platform collection of a game RomM did not confirm ([#2650](https://github.com/danielcopper/romm-tender/issues/2650)) ([0be2759](https://github.com/danielcopper/romm-tender/commit/0be27590681c847d6b9e73cfb36ffb48ef55f589)), refs [#2490](https://github.com/danielcopper/romm-tender/issues/2490)
* **logging:** record a frontend log line at the level its caller named ([#1956](https://github.com/danielcopper/romm-tender/issues/1956)) ([b5ab0a5](https://github.com/danielcopper/romm-tender/commit/b5ab0a57ce089afe61f8f58acfcc7db1a3ebfaf0)), refs [#1954](https://github.com/danielcopper/romm-tender/issues/1954)
* **panel:** offer no press a stranded panel cannot carry out ([#2299](https://github.com/danielcopper/romm-tender/issues/2299)) ([69e8256](https://github.com/danielcopper/romm-tender/commit/69e82561a0a56726e372ce148530fa9897013237))
* **panel:** the notifications-unavailable notice says a few failures are reported only by a notification ([#2132](https://github.com/danielcopper/romm-tender/issues/2132)) ([0f62d86](https://github.com/danielcopper/romm-tender/commit/0f62d863976b245e92f876d870c345d0ce024370)), refs [#2130](https://github.com/danielcopper/romm-tender/issues/2130)
* **qam:** answer the QAM's visibility where no navigation tree exists ([#1970](https://github.com/danielcopper/romm-tender/issues/1970)) ([4553861](https://github.com/danielcopper/romm-tender/commit/45538616eb4a2ef91ff5e7e307ef0dd2bc4127de)), refs [#1948](https://github.com/danielcopper/romm-tender/issues/1948)
* **qam:** judge a focusable row by what Steam's nav node reads ([#1972](https://github.com/danielcopper/romm-tender/issues/1972)) ([72a855b](https://github.com/danielcopper/romm-tender/commit/72a855b1dcf7be156a37fb86dd456ea2474507c8)), refs [#1930](https://github.com/danielcopper/romm-tender/issues/1930)
* **qam:** keep the focus ring's room in every scroll region ([#1982](https://github.com/danielcopper/romm-tender/issues/1982)) ([5e13dc0](https://github.com/danielcopper/romm-tender/commit/5e13dc010801374bf6b1d35098b2ae530f0497e0)), refs [#1981](https://github.com/danielcopper/romm-tender/issues/1981)
* **qam:** keep the grid images count honest after a removal ([#1985](https://github.com/danielcopper/romm-tender/issues/1985)) ([c86339f](https://github.com/danielcopper/romm-tender/commit/c86339ff5ea729b2af4388724250dae3b41ea23f)), refs [#1817](https://github.com/danielcopper/romm-tender/issues/1817)
* **qam:** landing on Tender's Quick Access icon takes focus off the strip ([#2422](https://github.com/danielcopper/romm-tender/issues/2422)) ([cc5b81f](https://github.com/danielcopper/romm-tender/commit/cc5b81fb2b91ab0c293e2238e781dd35b1b4185b)), refs [#2418](https://github.com/danielcopper/romm-tender/issues/2418)
* **qam:** name the set the BIOS held ratio counts over ([#1971](https://github.com/danielcopper/romm-tender/issues/1971)) ([0a81e75](https://github.com/danielcopper/romm-tender/commit/0a81e75c992f55af20315f7dd6aa6f33f25a7564)), refs [#1910](https://github.com/danielcopper/romm-tender/issues/1910)
* **qam:** widen wide pages through Steam's own render of the QAM host ([#2827](https://github.com/danielcopper/romm-tender/issues/2827)) ([5b8a49c](https://github.com/danielcopper/romm-tender/commit/5b8a49c0fd1f1d877286e8ba717b4e7345165227)), refs [#2818](https://github.com/danielcopper/romm-tender/issues/2818)
* **readme:** read the release badge's version from the release manifest ([#1926](https://github.com/danielcopper/romm-tender/issues/1926)) ([79323db](https://github.com/danielcopper/romm-tender/commit/79323dbdca1df4fb405f6d92aa66233c0a24b81c))
* **romm:** a reply from the server or a local disk fault is never read as the server being unreachable ([#2393](https://github.com/danielcopper/romm-tender/issues/2393)) ([269740f](https://github.com/danielcopper/romm-tender/commit/269740f51b815c93a06dcc83df823512fd18cb90))
* **romm:** keep credentials out of error texts, tracebacks and logs ([#2495](https://github.com/danielcopper/romm-tender/issues/2495)) ([b15543a](https://github.com/danielcopper/romm-tender/commit/b15543ac33c4fb8ce25833627f91be23ad5bb286)), refs [#1184](https://github.com/danielcopper/romm-tender/issues/1184)
* **romm:** refuse a ROM answer whose id is not the number asked for ([#2951](https://github.com/danielcopper/romm-tender/issues/2951)) ([bbb003b](https://github.com/danielcopper/romm-tender/commit/bbb003b039ffa879cc37029fe02cf6b8cdf04924))
* **saves:** a copy into a slot with newer changes from another device changes nothing ([#2655](https://github.com/danielcopper/romm-tender/issues/2655)) ([db73e7b](https://github.com/danielcopper/romm-tender/commit/db73e7b163ebb850ee3440bd9d549ff258304181)), refs [#2515](https://github.com/danielcopper/romm-tender/issues/2515)
* **saves:** a save download marks this device current on RomM only once the file is in place ([#2666](https://github.com/danielcopper/romm-tender/issues/2666)) ([cf7f3da](https://github.com/danielcopper/romm-tender/commit/cf7f3da07032624f54f662ee1808de4f5086b657)), refs [#2664](https://github.com/danielcopper/romm-tender/issues/2664)
* **saves:** a save sync of a ROM RomM no longer has says so instead of failing its uploads ([#2850](https://github.com/danielcopper/romm-tender/issues/2850)) ([177e126](https://github.com/danielcopper/romm-tender/commit/177e12627bbc523a4eae014b9b5891be4dc77bc0)), refs [#2837](https://github.com/danielcopper/romm-tender/issues/2837)
* **saves:** a sync before a start can still run after the launch check stopped waiting for it ([#2621](https://github.com/danielcopper/romm-tender/issues/2621)) ([7b3f543](https://github.com/danielcopper/romm-tender/commit/7b3f5439fc0cc76db41a4f0266145917615136f4)), refs [#2184](https://github.com/danielcopper/romm-tender/issues/2184)
* **saves:** answer a sync refused before it starts with synced ([#2753](https://github.com/danielcopper/romm-tender/issues/2753)) ([836e919](https://github.com/danielcopper/romm-tender/commit/836e919e7ef8b8d022eb34660c522aab6c6395d0))
* **saves:** change the slot only once every backup of a slot switch went through ([#2588](https://github.com/danielcopper/romm-tender/issues/2588)) ([0d4c928](https://github.com/danielcopper/romm-tender/commit/0d4c92812bc92e63fef12fc2d38b3ffcbe563606)), refs [#2505](https://github.com/danielcopper/romm-tender/issues/2505)
* **saves:** every save operation reaches RomM through one entry that registers the device ([#2524](https://github.com/danielcopper/romm-tender/issues/2524)) ([d970d76](https://github.com/danielcopper/romm-tender/commit/d970d76ca7e342d42745cff2d811d9ffecb1c3dd)), refs [#2517](https://github.com/danielcopper/romm-tender/issues/2517) [#2055](https://github.com/danielcopper/romm-tender/issues/2055)
* **saves:** keep the active slot when a copy fails, and leave no partial download behind ([#2514](https://github.com/danielcopper/romm-tender/issues/2514)) ([c1e3937](https://github.com/danielcopper/romm-tender/commit/c1e3937e77f4ddaba2ee53076839f0baa219b429)), refs [#2379](https://github.com/danielcopper/romm-tender/issues/2379)
* **saves:** no save sync changes the save of a game that is running ([#2643](https://github.com/danielcopper/romm-tender/issues/2643)) ([67bd204](https://github.com/danielcopper/romm-tender/commit/67bd2044f9827dafa424362ff3e50845085b5ed8)), refs [#2620](https://github.com/danielcopper/romm-tender/issues/2620)
* **saves:** no slot setup for a game whose saves cannot sync, and Sync All counts only what it compared ([#2662](https://github.com/danielcopper/romm-tender/issues/2662)) ([c813804](https://github.com/danielcopper/romm-tender/commit/c8138048f4dad148b4432db7a2364e76ebeb76e3)), refs [#2153](https://github.com/danielcopper/romm-tender/issues/2153) [#2151](https://github.com/danielcopper/romm-tender/issues/2151)
* **saves:** set every local save aside and record each step of a slot switch ([#2745](https://github.com/danielcopper/romm-tender/issues/2745)) ([629591d](https://github.com/danielcopper/romm-tender/commit/629591d2c17af2fdfd3238b1756059f7b30acb84)), refs [#2729](https://github.com/danielcopper/romm-tender/issues/2729)
* **saves:** stop Keep Local's toast claiming an upload that did not happen ([#2723](https://github.com/danielcopper/romm-tender/issues/2723)) ([7a2526b](https://github.com/danielcopper/romm-tender/commit/7a2526b9b466a658bcd2ab4abeb07483d2616d3f)), refs [#2721](https://github.com/danielcopper/romm-tender/issues/2721)
* **saves:** sync no save at a place the resolver did not read from the emulator's own settings ([#2350](https://github.com/danielcopper/romm-tender/issues/2350)) ([187db4f](https://github.com/danielcopper/romm-tender/commit/187db4f7306cb094f30826300a3ac5c22c56b3e8)), refs [#2286](https://github.com/danielcopper/romm-tender/issues/2286)
* **saves:** warn before leaving a version whose saves were never synced ([#2500](https://github.com/danielcopper/romm-tender/issues/2500)) ([52c2f97](https://github.com/danielcopper/romm-tender/commit/52c2f978e05e4b3fa9351510fc7ef7676f702c7b)), refs [#1683](https://github.com/danielcopper/romm-tender/issues/1683)
* **saves:** write the save-slot list's state under the ROM's lock ([#2376](https://github.com/danielcopper/romm-tender/issues/2376)) ([ea26578](https://github.com/danielcopper/romm-tender/commit/ea2657899ea43316f95da2513ce39d3dc0fae214)), refs [#2361](https://github.com/danielcopper/romm-tender/issues/2361)
* **services:** hold every background task until it ends, and fail CI on one created outside BackgroundTasks ([#2433](https://github.com/danielcopper/romm-tender/issues/2433)) ([c0e01cf](https://github.com/danielcopper/romm-tender/commit/c0e01cfd68ae30ba29b13beb5ad64842a6e223e1)), refs [#1161](https://github.com/danielcopper/romm-tender/issues/1161)
* **session:** toast the migration sentence after a game exits, and nothing while save sync is off ([#2489](https://github.com/danielcopper/romm-tender/issues/2489)) ([fa5eb9c](https://github.com/danielcopper/romm-tender/commit/fa5eb9c84644b8c3cc3ed188fac62dc037ba582b)), refs [#1021](https://github.com/danielcopper/romm-tender/issues/1021)
* **shortcuts:** confirm a launch-options write from Steam's shortcut file when its re-read shows the old value ([#2358](https://github.com/danielcopper/romm-tender/issues/2358)) ([a0d4601](https://github.com/danielcopper/romm-tender/commit/a0d4601aebd48042c2a0faf1d80a1902dd124804))
* **shortcuts:** log what the re-read saw when a launch-options confirm fails ([#2351](https://github.com/danielcopper/romm-tender/issues/2351)) ([0700ac5](https://github.com/danielcopper/romm-tender/commit/0700ac518230afed13c69989cddcbc2ce8f6da53))
* **shortcuts:** re-read launch options before reporting a failed confirm ([#2287](https://github.com/danielcopper/romm-tender/issues/2287)) ([dc435b8](https://github.com/danielcopper/romm-tender/commit/dc435b89b3b0ea8a1bd2d6cf99ddd63a4e921d37)), refs [#2279](https://github.com/danielcopper/romm-tender/issues/2279)
* six small backend fixes — atomic retroarch.cfg write, 0600 settings backup, and four more ([#2049](https://github.com/danielcopper/romm-tender/issues/2049)) ([77464c0](https://github.com/danielcopper/romm-tender/commit/77464c027994bd3faec40b5934bfe9d0396ab505)), refs [#1871](https://github.com/danielcopper/romm-tender/issues/1871) [#1166](https://github.com/danielcopper/romm-tender/issues/1166) [#941](https://github.com/danielcopper/romm-tender/issues/941) [#1016](https://github.com/danielcopper/romm-tender/issues/1016) [#1132](https://github.com/danielcopper/romm-tender/issues/1132) [#810](https://github.com/danielcopper/romm-tender/issues/810)
* small behaviour bugs across settings, the library sync, artwork and saves ([#2842](https://github.com/danielcopper/romm-tender/issues/2842)) ([ead5f84](https://github.com/danielcopper/romm-tender/commit/ead5f84d0477e5920684fc302dee4dcd9a79d404)), refs [#2776](https://github.com/danielcopper/romm-tender/issues/2776)
* **startup:** the check asks the module registry, never steam's runtime state ([#1947](https://github.com/danielcopper/romm-tender/issues/1947)) ([269671f](https://github.com/danielcopper/romm-tender/commit/269671f7109e3936ff000f897d3a7c7dd97e4140)), refs [#1945](https://github.com/danielcopper/romm-tender/issues/1945)
* **steam:** the backend and the frontend fold collection names by one rule ([#2135](https://github.com/danielcopper/romm-tender/issues/2135)) ([5c45843](https://github.com/danielcopper/romm-tender/commit/5c4584341f5487e83011ac3241745d0ce1ec12d0)), refs [#2131](https://github.com/danielcopper/romm-tender/issues/2131)
* **sync:** a sync that fails is reported by a toast and on the Sync page ([#2122](https://github.com/danielcopper/romm-tender/issues/2122)) ([6a4271a](https://github.com/danielcopper/romm-tender/commit/6a4271a974795f922a99d726da9c265c17dce418)), refs [#2117](https://github.com/danielcopper/romm-tender/issues/2117)
* **sync:** converge a game a collection brings in to one shortcut ([#2696](https://github.com/danielcopper/romm-tender/issues/2696)) ([63f32f7](https://github.com/danielcopper/romm-tender/commit/63f32f7da99383e6e9498d27ab9c9863d80de009)), refs [#2661](https://github.com/danielcopper/romm-tender/issues/2661)
* **sync:** converge a game with more than one bound shortcut to one ([#2652](https://github.com/danielcopper/romm-tender/issues/2652)) ([db49142](https://github.com/danielcopper/romm-tender/commit/db49142da9e44e15faea420fcf70ff38face37c1)), refs [#2645](https://github.com/danielcopper/romm-tender/issues/2645)
* **sync:** count a game only collections reach as its collection units collapse it ([#2545](https://github.com/danielcopper/romm-tender/issues/2545)) ([65be020](https://github.com/danielcopper/romm-tender/commit/65be020656c33b3a7b2486dc40bbec182793a5f5)), refs [#2536](https://github.com/danielcopper/romm-tender/issues/2536)
* **sync:** count the rebind a platform makes for a version a skipped collection still lists ([#2550](https://github.com/danielcopper/romm-tender/issues/2550)) ([8878d1f](https://github.com/danielcopper/romm-tender/commit/8878d1f79b9b2b7c23b11c6e88b8bac42a4a9313)), refs [#2544](https://github.com/danielcopper/romm-tender/issues/2544)
* **sync:** give a game split across collections the version the rules pick over all of them ([#2619](https://github.com/danielcopper/romm-tender/issues/2619)) ([c8aa3dd](https://github.com/danielcopper/romm-tender/commit/c8aa3dd6c78cc91b5b9cb1db13784ded02af1f0a)), refs [#2543](https://github.com/danielcopper/romm-tender/issues/2543)
* **sync:** keep a game's key when the version carrying it is not listed ([#2660](https://github.com/danielcopper/romm-tender/issues/2660)) ([f9de250](https://github.com/danielcopper/romm-tender/commit/f9de2507ff85507825871f851e7af107ab9586d1)), refs [#2646](https://github.com/danielcopper/romm-tender/issues/2646)
* **sync:** keep a version hidden in RomM in its platform's collection whether its collection is skipped or fetched ([#2559](https://github.com/danielcopper/romm-tender/issues/2559)) ([287ad3b](https://github.com/danielcopper/romm-tender/commit/287ad3ba6e02c043266d646fb4bb77ea7ac74db6)), refs [#2549](https://github.com/danielcopper/romm-tender/issues/2549)
* **sync:** keep a version-switched game's shortcut while a collection delivers the game ([#2539](https://github.com/danielcopper/romm-tender/issues/2539)) ([530aa35](https://github.com/danielcopper/romm-tender/commit/530aa351b7536c55373ae7875526f228e1e2b3ef)), refs [#2533](https://github.com/danielcopper/romm-tender/issues/2533)
* **sync:** key a platform unit's roms against the resident keys the preview reads ([#2622](https://github.com/danielcopper/romm-tender/issues/2622)) ([3f4ef7e](https://github.com/danielcopper/romm-tender/commit/3f4ef7e7f5d38d39dd7333332df2062099efa1ce)), refs [#2617](https://github.com/danielcopper/romm-tender/issues/2617)
* **sync:** name a platform collection in the preview the way the apply does ([#2561](https://github.com/danielcopper/romm-tender/issues/2561)) ([b7a0704](https://github.com/danielcopper/romm-tender/commit/b7a0704da39f62ddae0ecb408c259f7590663390)), refs [#2558](https://github.com/danielcopper/romm-tender/issues/2558)
* **sync:** name every platform the sync files by RomM's platform listing ([#2572](https://github.com/danielcopper/romm-tender/issues/2572)) ([34104a2](https://github.com/danielcopper/romm-tender/commit/34104a2d3444c28a789caf54cc2a9744cf077b11)), refs [#2564](https://github.com/danielcopper/romm-tender/issues/2564)
* **sync:** prefer a version with a file and refuse to download one without ([#2377](https://github.com/danielcopper/romm-tender/issues/2377)) ([da5c20f](https://github.com/danielcopper/romm-tender/commit/da5c20fb93fd3755207d47804df1522a5946ffdc)), refs [#2196](https://github.com/danielcopper/romm-tender/issues/2196)
* **sync:** take a game the user hid in RomM out of Steam ([#2714](https://github.com/danielcopper/romm-tender/issues/2714)) ([8fe5d57](https://github.com/danielcopper/romm-tender/commit/8fe5d577a7d34d220d394b2b716515cacc42b65b)), refs [#2502](https://github.com/danielcopper/romm-tender/issues/2502)
* **sync:** the preview counts collection changes by the names Steam holds ([#2129](https://github.com/danielcopper/romm-tender/issues/2129)) ([f304c55](https://github.com/danielcopper/romm-tender/commit/f304c55e429261e0d68bb8a4293daed6e56c1920)), refs [#2101](https://github.com/danielcopper/romm-tender/issues/2101)
* **sync:** unbind a removed shortcut's row only once the panel reports it gone ([#2674](https://github.com/danielcopper/romm-tender/issues/2674)) ([a26d487](https://github.com/danielcopper/romm-tender/commit/a26d487711952e7348f979ae641998a7e93d766e)), refs [#2653](https://github.com/danielcopper/romm-tender/issues/2653)
* **sync:** walk RomM's list pages in id order so a concurrent scan cannot shift them ([#2349](https://github.com/danielcopper/romm-tender/issues/2349)) ([a9b6ae3](https://github.com/danielcopper/romm-tender/commit/a9b6ae3216826e0f920477443b90164363c96ce4)), refs [#2346](https://github.com/danielcopper/romm-tender/issues/2346)
* **ui:** a game whose local file is missing says up front when RomM holds no file to download again ([#2400](https://github.com/danielcopper/romm-tender/issues/2400)) ([2779956](https://github.com/danielcopper/romm-tender/commit/2779956381c6d2afff1b3debbfe798a133ac3362)), refs [#2399](https://github.com/danielcopper/romm-tender/issues/2399)
* **ui:** a refused restore or copy says nothing, and the slot panels' expanded state is lost or stale ([#2396](https://github.com/danielcopper/romm-tender/issues/2396)) ([8712b60](https://github.com/danielcopper/romm-tender/commit/8712b60f1f7bd5fb1af3fc14d89730970a724f9f)), refs [#1020](https://github.com/danielcopper/romm-tender/issues/1020)
* **ui:** eight small fixes — the game's own BIOS answer, slow Steam entries keep their binding, Manual archive, and five more ([#2053](https://github.com/danielcopper/romm-tender/issues/2053)) ([c6442ca](https://github.com/danielcopper/romm-tender/commit/c6442ca3b3d11e412a8b47188a9979b47f3ceb76))
* **ui:** every wait in the panel shows Play's throbber ([#2673](https://github.com/danielcopper/romm-tender/issues/2673)) ([637336f](https://github.com/danielcopper/romm-tender/commit/637336f6919f70dfe31c56566e2fe8bbd4d66838)), refs [#2663](https://github.com/danielcopper/romm-tender/issues/2663) [#2669](https://github.com/danielcopper/romm-tender/issues/2669)
* **ui:** find Steam's controller glyph by the export names it carries today ([#2752](https://github.com/danielcopper/romm-tender/issues/2752)) ([97c2509](https://github.com/danielcopper/romm-tender/commit/97c250900b54b80f27af249aa3e35d7b76c1bc07)), refs [#2454](https://github.com/danielcopper/romm-tender/issues/2454)
* **ui:** follow a version switch in Big Picture's disc selector and Saves tab ([#2871](https://github.com/danielcopper/romm-tender/issues/2871)) ([81a7752](https://github.com/danielcopper/romm-tender/commit/81a77522c4d18ff7aafbb08e34a961a1a18bdfc0)), refs [#2763](https://github.com/danielcopper/romm-tender/issues/2763)
* **ui:** give every focus group a flow-children value Steam knows ([#2713](https://github.com/danielcopper/romm-tender/issues/2713)) ([1b843ba](https://github.com/danielcopper/romm-tender/commit/1b843ba4c1ab786ddbdd907701e05256a02d04a6)), refs [#2711](https://github.com/danielcopper/romm-tender/issues/2711)
* **ui:** move through the play row's buttons with left and right again ([#2710](https://github.com/danielcopper/romm-tender/issues/2710)) ([df60c66](https://github.com/danielcopper/romm-tender/commit/df60c669f72277b8e33c589acfbb8a21f8a629cb))
* **ui:** play says syncing saves only while a sync runs ([#2679](https://github.com/danielcopper/romm-tender/issues/2679)) ([9112635](https://github.com/danielcopper/romm-tender/commit/911263574c7100f9f7e6b44beb835921a1030ba2)), refs [#2152](https://github.com/danielcopper/romm-tender/issues/2152)
* **ui:** read what Force Full Sync clears, and catch a render failure on the game page ([#2344](https://github.com/danielcopper/romm-tender/issues/2344)) ([a63803f](https://github.com/danielcopper/romm-tender/commit/a63803f034fe3ef785ecfcc353b4f89bd32192ad)), refs [#1859](https://github.com/danielcopper/romm-tender/issues/1859) [#1018](https://github.com/danielcopper/romm-tender/issues/1018)
* **ui:** show no space requirement for a ROM RomM states 0 bytes for, and say why the size's two writes agree ([#2605](https://github.com/danielcopper/romm-tender/issues/2605)) ([593a62a](https://github.com/danielcopper/romm-tender/commit/593a62a2bce3e1c6a0912283d5cb39e17815a6cd)), refs [#2604](https://github.com/danielcopper/romm-tender/issues/2604)
* **ui:** turn Play into Resolve Conflict when Sync Save Files finds a conflict ([#2649](https://github.com/danielcopper/romm-tender/issues/2649)) ([1eb406f](https://github.com/danielcopper/romm-tender/commit/1eb406f411f5333082059b3fbc1273482903e7cd)), refs [#2357](https://github.com/danielcopper/romm-tender/issues/2357)
* **ui:** word the refusal of an invalid server URL one way ([#2727](https://github.com/danielcopper/romm-tender/issues/2727)) ([50ab442](https://github.com/danielcopper/romm-tender/commit/50ab442ea033a89a0071313fec87a8ea3191f09a))
* **version-switch:** rank the version picker's default by the default version RomM states live ([#2476](https://github.com/danielcopper/romm-tender/issues/2476)) ([867938d](https://github.com/danielcopper/romm-tender/commit/867938da44a3b6655b5a87edea93617ec5ef9ede)), refs [#743](https://github.com/danielcopper/romm-tender/issues/743)
* **versions:** say what a second shortcut of a game means, and show RomM's default as Default ([#2665](https://github.com/danielcopper/romm-tender/issues/2665)) ([fec0bfe](https://github.com/danielcopper/romm-tender/commit/fec0bfe66235956ae65da93f09ed184f24aa8391)), refs [#2647](https://github.com/danielcopper/romm-tender/issues/2647)
* **versions:** the version picker stays disabled until its switch's own reload lands ([#2683](https://github.com/danielcopper/romm-tender/issues/2683)) ([840efac](https://github.com/danielcopper/romm-tender/commit/840efacd47acd89692d80dca83a7d886dc373eb5))


### Performance Improvements

* **build:** transpile typescript per file instead of compiling the program ([#2095](https://github.com/danielcopper/romm-tender/issues/2095)) ([bbf4fec](https://github.com/danielcopper/romm-tender/commit/bbf4fec7f85d64d4edb99a2f60adaf4bb457f0d4)), refs [#2039](https://github.com/danielcopper/romm-tender/issues/2039)
* **firmware:** read the synced platforms with one query ([#2326](https://github.com/danielcopper/romm-tender/issues/2326)) ([7f5824e](https://github.com/danielcopper/romm-tender/commit/7f5824e63d52adc87d90e96de47519ccfeef573f)), refs [#2256](https://github.com/danielcopper/romm-tender/issues/2256)
* **gate:** run the gate's independent steps side by side ([#2086](https://github.com/danielcopper/romm-tender/issues/2086)) ([5114375](https://github.com/danielcopper/romm-tender/commit/511437521d6822f708d71b4f536ea16e07210907))
* **romm:** read liveness probes and sibling stubs from /api/roms/{id}/simple ([#2355](https://github.com/danielcopper/romm-tender/issues/2355)) ([a376e7d](https://github.com/danielcopper/romm-tender/commit/a376e7df908eac29f74d806b0d893ccb7521c29b)), refs [#2353](https://github.com/danielcopper/romm-tender/issues/2353)
* **saves:** resolve a game's emulator once per save-sync availability read ([#2848](https://github.com/danielcopper/romm-tender/issues/2848)) ([5bc53c8](https://github.com/danielcopper/romm-tender/commit/5bc53c864af6043867b18aca3cb900844269aa00)), refs [#2720](https://github.com/danielcopper/romm-tender/issues/2720)
* **saves:** scope negotiate to the ROMs the device asks about ([#2352](https://github.com/danielcopper/romm-tender/issues/2352)) ([f4d6034](https://github.com/danielcopper/romm-tender/commit/f4d6034956f7bc422c33f712d1a5bbcccdfa3b0d)), refs [#1978](https://github.com/danielcopper/romm-tender/issues/1978)
* **sync:** walk a collection only for the members no platform unit ([762d8c1](https://github.com/danielcopper/romm-tender/commit/762d8c13daa7d6800bd40093cd6c8e3c89da5f9b)), refs [#2356](https://github.com/danielcopper/romm-tender/issues/2356)
* **sync:** walk a collection only for the members no platform unit delivered ([#2372](https://github.com/danielcopper/romm-tender/issues/2372)) ([762d8c1](https://github.com/danielcopper/romm-tender/commit/762d8c13daa7d6800bd40093cd6c8e3c89da5f9b))
* **test:** run the backend suite in parallel with pytest-xdist ([#2063](https://github.com/danielcopper/romm-tender/issues/2063)) ([aacd485](https://github.com/danielcopper/romm-tender/commit/aacd4850156f51378d214cc065fe7a9dad0a51c4)), refs [#2039](https://github.com/danielcopper/romm-tender/issues/2039)
* **test:** run the frontend suite on vmForks and import jest-dom per file ([#2070](https://github.com/danielcopper/romm-tender/issues/2070)) ([a584d9b](https://github.com/danielcopper/romm-tender/commit/a584d9be183bc9b9df8dda28c099ad1810492287))

## [0.33.1](https://github.com/danielcopper/romm-tender/compare/tender-v0.33.0...tender-v0.33.1) (2026-11-17)


### Bug Fixes

* **qam:** widen the wide pages again on Steam's current client ([#2818](https://github.com/danielcopper/romm-tender/issues/2818))

## [0.33.0](https://github.com/danielcopper/romm-tender/compare/tender-v0.32.0...tender-v0.33.0) (2026-09-14)


### Features

* **connection:** send custom HTTP headers to a RomM behind an authenticating proxy ([#1891](https://github.com/danielcopper/romm-tender/issues/1891)) ([f4f2fc0](https://github.com/danielcopper/romm-tender/commit/f4f2fc017ab31b4a26573ab6943a2e2d89a03047)), closes [#1822](https://github.com/danielcopper/romm-tender/issues/1822)
* **data:** move user data to the user's own home directory ([#1868](https://github.com/danielcopper/romm-tender/issues/1868)) ([15eaf63](https://github.com/danielcopper/romm-tender/commit/15eaf63815b7cb8a82f71d08c5a71811e7c09908)), closes [#1547](https://github.com/danielcopper/romm-tender/issues/1547)
* **identity:** name the plugin romm-tender and pin its shipped folder ([#1878](https://github.com/danielcopper/romm-tender/issues/1878)) ([1b4f37c](https://github.com/danielcopper/romm-tender/commit/1b4f37c29600edea4adc5a405afbe6806ddd60aa))
* **qam:** a Settings page of five sections, and one table for every pane ([#1873](https://github.com/danielcopper/romm-tender/issues/1873)) ([4df8102](https://github.com/danielcopper/romm-tender/commit/4df8102852156d489c967caef6d74e96599c72da)), closes [#1816](https://github.com/danielcopper/romm-tender/issues/1816)
* **saves:** read a game's save set from the emulator that writes it ([#1861](https://github.com/danielcopper/romm-tender/issues/1861)) ([a278274](https://github.com/danielcopper/romm-tender/commit/a2782741032ce05d0e8a7c997725cb6a4256109e))
* **shortcuts:** move the launcher out of the plugin folder ([#1875](https://github.com/danielcopper/romm-tender/issues/1875)) ([33dbe3b](https://github.com/danielcopper/romm-tender/commit/33dbe3bb2fea35824e036da0c1f3655c303ec024))


### Bug Fixes

* **bios:** a BIOS answer is about the emulator that launches ([#1895](https://github.com/danielcopper/romm-tender/issues/1895)) ([491d6f3](https://github.com/danielcopper/romm-tender/commit/491d6f3a1fd0ffd5825f06b16d47948bb89bb4a0))
* **hooks:** keep a partly staged file partly staged ([#1874](https://github.com/danielcopper/romm-tender/issues/1874)) ([fc3b41a](https://github.com/danielcopper/romm-tender/commit/fc3b41a19d455583819fdd8b722d3a9cdcef4ea9))
* **qam:** every BIOS surface words its state from one module ([#1913](https://github.com/danielcopper/romm-tender/issues/1913)) ([169343f](https://github.com/danielcopper/romm-tender/commit/169343f6fdc0bb267f226c8f6876d8a876d349d7))
* **qam:** make four unreachable notices focus stops, and catch the next one ([#1869](https://github.com/danielcopper/romm-tender/issues/1869)) ([54494b5](https://github.com/danielcopper/romm-tender/commit/54494b5faa1732ba593751ff0062d9df362e98d3)), closes [#1842](https://github.com/danielcopper/romm-tender/issues/1842)
* **qam:** the BIOS surfaces say only what the answer supports ([#1908](https://github.com/danielcopper/romm-tender/issues/1908)) ([fdd4fcf](https://github.com/danielcopper/romm-tender/commit/fdd4fcfcb41bf72c2fc5d94e5636725c09f8446e))

## [0.32.0](https://github.com/danielcopper/romm-tender/compare/tender-v0.31.0...tender-v0.32.0) (2026-09-08)


### Features

* **bios:** answer a folder requirement from what the folder holds ([#1828](https://github.com/danielcopper/romm-tender/issues/1828)) ([2621841](https://github.com/danielcopper/romm-tender/commit/262184186e09c137e146645bb7e21869085f56b1))
* **emulators:** read the emulator catalogue through the vendored resolver ([#1849](https://github.com/danielcopper/romm-tender/issues/1849)) ([374ca8f](https://github.com/danielcopper/romm-tender/commit/374ca8f1eeda1f6faf481309f432e68782dcfb60))
* **firmware:** answer BIOS requirements from the installed cores ([#1807](https://github.com/danielcopper/romm-tender/issues/1807)) ([8b14686](https://github.com/danielcopper/romm-tender/commit/8b146862b74d6264db0da6cb16b63451eb9318f2))
* **qam:** a Sync page, and a Main reduced to what it states ([#1863](https://github.com/danielcopper/romm-tender/issues/1863)) ([7c7cb17](https://github.com/danielcopper/romm-tender/commit/7c7cb174a674001f1116738e2a8de02b6cde372c)), closes [#1814](https://github.com/danielcopper/romm-tender/issues/1814)
* **qam:** a wide-page frame fit for pages without tabs or a list ([#1846](https://github.com/danielcopper/romm-tender/issues/1846)) ([bcbbb1f](https://github.com/danielcopper/romm-tender/commit/bcbbb1f859c404469d2c05402de3899295499380))
* **qam:** everything about a platform on one wide page ([#1836](https://github.com/danielcopper/romm-tender/issues/1836)) ([5f3e970](https://github.com/danielcopper/romm-tender/commit/5f3e97087249597d747a62e4adc5286926a0e0f0))
* **qam:** the wide-page frame ([#1823](https://github.com/danielcopper/romm-tender/issues/1823)) ([f23acb0](https://github.com/danielcopper/romm-tender/commit/f23acb00cd393867bd6b857b4fe6423faaeca245))
* **qam:** the wide-page frame, verified on the device ([#1825](https://github.com/danielcopper/romm-tender/issues/1825)) ([4d2fbc1](https://github.com/danielcopper/romm-tender/commit/4d2fbc17e1023a23ae6fec42098cdca731c6d9e7))
* **qam:** warn against removing the pre-rename install ([#1865](https://github.com/danielcopper/romm-tender/issues/1865)) ([fa29b17](https://github.com/danielcopper/romm-tender/commit/fa29b172af2df07c5e43c61f1e7c25cae9d4ac49))
* **saves:** show the last known slots while RomM is unreachable ([#1756](https://github.com/danielcopper/romm-tender/issues/1756)) ([2a860d5](https://github.com/danielcopper/romm-tender/commit/2a860d5d4d45e0721f7d2c962ad0dabcf5d3236d)), closes [#1755](https://github.com/danielcopper/romm-tender/issues/1755)
* **sync:** keep a computed preview alive when you leave the page ([#1788](https://github.com/danielcopper/romm-tender/issues/1788)) ([390aa0b](https://github.com/danielcopper/romm-tender/commit/390aa0b9b62d9a45939d83e3747e73b3c3905762))
* **sync:** per-platform preview breakdown, run history read and a persisted Skip preview ([#1839](https://github.com/danielcopper/romm-tender/issues/1839)) ([458f035](https://github.com/danielcopper/romm-tender/commit/458f0350061455fc4832bca7c79c65f2a422b2b8))


### Bug Fixes

* **dev:** follow the Big Picture window Steam replaces ([#1824](https://github.com/danielcopper/romm-tender/issues/1824)) ([24c1aed](https://github.com/danielcopper/romm-tender/commit/24c1aed7a78ce0c2e67bae5a6a20d75d7148d68b))
* **downloads:** notify download-store subscribers instead of polling ([#1773](https://github.com/danielcopper/romm-tender/issues/1773)) ([e3f7963](https://github.com/danielcopper/romm-tender/commit/e3f7963bab5719bd80d0adf6d8235384b7e68875))
* **library:** refused writes revert and say why, and two Platforms detail defects ([#1844](https://github.com/danielcopper/romm-tender/issues/1844)) ([bb790c4](https://github.com/danielcopper/romm-tender/commit/bb790c4c4e1992c313e91f83890fd293696850f3))
* **paths:** one spelling for a RetroDECK root reached through a symlink ([#1860](https://github.com/danielcopper/romm-tender/issues/1860)) ([bd8e6f0](https://github.com/danielcopper/romm-tender/commit/bd8e6f0e613185f49fa2adaaf6517f2968626619)), closes [#1838](https://github.com/danielcopper/romm-tender/issues/1838)
* **saves:** name no slot until one has been answered ([#1753](https://github.com/danielcopper/romm-tender/issues/1753)) ([5bb0310](https://github.com/danielcopper/romm-tender/commit/5bb0310614c878e5ceb598ef0c7059cdab87995d)), closes [#1747](https://github.com/danielcopper/romm-tender/issues/1747)
* **sync:** hold no database transaction across filesystem work ([#1799](https://github.com/danielcopper/romm-tender/issues/1799)) ([f56de16](https://github.com/danielcopper/romm-tender/commit/f56de16cb2488f348c6ae37f8ab3c03fbc5cf3cc))
* **sync:** make an empty sibling-group key impossible ([#1797](https://github.com/danielcopper/romm-tender/issues/1797)) ([8c23a53](https://github.com/danielcopper/romm-tender/commit/8c23a53b0541582343c32dae93a945ab8a27bc33))
* **ui:** bind the save tab's two write-backs to the rom they were issued for ([#1760](https://github.com/danielcopper/romm-tender/issues/1760)) ([91e7685](https://github.com/danielcopper/romm-tender/commit/91e7685a0e9525dda9c723a3c2792b282efa949b))
* **ui:** let the detail store recover from a read that threw ([#1763](https://github.com/danielcopper/romm-tender/issues/1763)) ([fd06559](https://github.com/danielcopper/romm-tender/commit/fd06559f453adfbbb7cf8ddf95277fbc044ce17e))
* **ui:** let the game page go back for a BIOS answer it could not get ([#1761](https://github.com/danielcopper/romm-tender/issues/1761)) ([b1d0095](https://github.com/danielcopper/romm-tender/commit/b1d0095c5139f07b5207bff6c70ab6d0aad6cdb0)), closes [#1752](https://github.com/danielcopper/romm-tender/issues/1752)
* **ui:** let the sync-progress store own whether a run is in flight ([#1775](https://github.com/danielcopper/romm-tender/issues/1775)) ([2a29dbf](https://github.com/danielcopper/romm-tender/commit/2a29dbf60c2c97107b9afb2489934a077a4c6570)), closes [#1019](https://github.com/danielcopper/romm-tender/issues/1019)
* **ui:** offer a resume only while something is left to skip ([#1790](https://github.com/danielcopper/romm-tender/issues/1790)) ([50dc17a](https://github.com/danielcopper/romm-tender/commit/50dc17acd66acc7081744562e58d9924787cbc62))
* **ui:** order two game-detail reads for the same rom by when they were issued ([#1745](https://github.com/danielcopper/romm-tender/issues/1745)) ([dfb99ac](https://github.com/danielcopper/romm-tender/commit/dfb99ac4f900795aada3334edbaf0645064f99b9))
* **ui:** re-read the installed rom on a version switch and drop the saves pane with its tab ([#1750](https://github.com/danielcopper/romm-tender/issues/1750)) ([7d47de3](https://github.com/danielcopper/romm-tender/commit/7d47de3dc9e1a51ed46e42eb4070488c1d9d4899))
* **ui:** stop a save-status broadcast from overrunning the play button's transient states ([#1765](https://github.com/danielcopper/romm-tender/issues/1765)) ([1c50e13](https://github.com/danielcopper/romm-tender/commit/1c50e130e61d48d6ed963820590af8580bf1201d))


### Performance Improvements

* **romm:** stop paying a full retry ladder per call while RomM is unreachable ([#1759](https://github.com/danielcopper/romm-tender/issues/1759)) ([189a186](https://github.com/danielcopper/romm-tender/commit/189a1866954d20f3cab8e8a8b639ccb1ae82ebc4)), closes [#1758](https://github.com/danielcopper/romm-tender/issues/1758)

## [0.31.0](https://github.com/danielcopper/romm-tender/compare/tender-v0.30.1...tender-v0.31.0) (2026-08-16)


### Features

* **brand:** add the TENDER banner lockup ([#1706](https://github.com/danielcopper/romm-tender/issues/1706)) ([17ccb76](https://github.com/danielcopper/romm-tender/commit/17ccb76da991144ba00d2161cbfd9e16b7ac354c))
* **brand:** rename the plugin to Tender ([#1707](https://github.com/danielcopper/romm-tender/issues/1707)) ([96b4e54](https://github.com/danielcopper/romm-tender/commit/96b4e54a4b81d8a6150ec8b1fcf13c34a17dd9e6))
* **downloads:** find the game already on the device under a different name ([#1733](https://github.com/danielcopper/romm-tender/issues/1733)) ([8b4288e](https://github.com/danielcopper/romm-tender/commit/8b4288e6cf56067833b5200069484e99ba387dd9)), closes [#260](https://github.com/danielcopper/romm-tender/issues/260)
* **downloads:** use ROM files already on the device instead of overwriting them ([#1712](https://github.com/danielcopper/romm-tender/issues/1712)) ([524f766](https://github.com/danielcopper/romm-tender/commit/524f76678ed30362b82a5a04075dd4f7bee4861e))


### Bug Fixes

* **bios:** tell a check that could not answer apart from one reporting no requirement ([#1703](https://github.com/danielcopper/romm-tender/issues/1703)) ([f528e23](https://github.com/danielcopper/romm-tender/commit/f528e233caa0454143884b230c9bf91da7f37f85))
* **brand:** give the README banner its animation back ([#1710](https://github.com/danielcopper/romm-tender/issues/1710)) ([74ae758](https://github.com/danielcopper/romm-tender/commit/74ae7589d88d0dc3b51aa950f6d0417bbdd3be3c))
* **ci:** copy the release zip somewhere writable before uploading ([#1711](https://github.com/danielcopper/romm-tender/issues/1711)) ([1044f1a](https://github.com/danielcopper/romm-tender/commit/1044f1a8091d6c058bc4ec1df12d04dde5483640))
* **saves:** correct the get_save_slots active_slot type and record the setup-path divergence ([#1723](https://github.com/danielcopper/romm-tender/issues/1723)) ([971efa8](https://github.com/danielcopper/romm-tender/commit/971efa86e577d640b202d1b6be58f6c5afe0db36))
* **ui:** bind the info panel's background reads to the rom they were issued for ([#1721](https://github.com/danielcopper/romm-tender/issues/1721)) ([220d8b2](https://github.com/danielcopper/romm-tender/commit/220d8b263664f1a47985e394230a7ff917ee30cf))
* **ui:** bind the save-sync display note to the rom it describes ([#1715](https://github.com/danielcopper/romm-tender/issues/1715)) ([d0e81d0](https://github.com/danielcopper/romm-tender/commit/d0e81d00d6297545613aa95ccf6bbb39185a29d9))
* **ui:** report a downed plugin backend instead of spinning forever ([#1732](https://github.com/danielcopper/romm-tender/issues/1732)) ([6fddbb7](https://github.com/danielcopper/romm-tender/commit/6fddbb7c600d1a826ded5a24a894294c4a82d7a6)), closes [#1730](https://github.com/danielcopper/romm-tender/issues/1730)

## [0.30.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.30.0...decky-romm-sync-v0.30.1) (2026-08-10)


### Bug Fixes

* **downloads:** do not bake a launch command for a download the system cannot launch ([#1659](https://github.com/danielcopper/decky-romm-sync/issues/1659)) ([19e8f1a](https://github.com/danielcopper/decky-romm-sync/commit/19e8f1ad0b638cb1c531e3c2e320a4ebc7c8519c))
* **platforms:** map RomM's "new-nintendo-3ds" slug to the n3ds system ([#1689](https://github.com/danielcopper/decky-romm-sync/issues/1689)) ([d331a61](https://github.com/danielcopper/decky-romm-sync/commit/d331a61c36a2c2ec738277990090c4284e6d735c)), closes [#1678](https://github.com/danielcopper/decky-romm-sync/issues/1678)
* **platforms:** map the atari8bit, mac and sega32 slugs to their systems ([#1691](https://github.com/danielcopper/decky-romm-sync/issues/1691)) ([dd0a21c](https://github.com/danielcopper/decky-romm-sync/commit/dd0a21cd93b742c12fc40602979424f6e036bf14))
* **platforms:** point both CD-i keys at the cdimono1 system ([#1702](https://github.com/danielcopper/decky-romm-sync/issues/1702)) ([3762073](https://github.com/danielcopper/decky-romm-sync/commit/3762073d5e1dbfe8b7efc7ffa742884c94213132))
* **ui:** bind the game-detail store's async folds to the rom they were read for ([#1675](https://github.com/danielcopper/decky-romm-sync/issues/1675)) ([f024631](https://github.com/danielcopper/decky-romm-sync/commit/f0246310e0a2e0530b28c6736cc870033b55343b))
* **ui:** follow the BIOS requirement across a version switch ([#1692](https://github.com/danielcopper/decky-romm-sync/issues/1692)) ([79ca59b](https://github.com/danielcopper/decky-romm-sync/commit/79ca59b2b86e5981c72384068bae4783dc3cd00d))
* **ui:** keep the play row mounted when the content-dir banner appears ([#1684](https://github.com/danielcopper/decky-romm-sync/issues/1684)) ([db26ec8](https://github.com/danielcopper/decky-romm-sync/commit/db26ec8eeae1908338eb9a07431cfa30df959f24))
* **ui:** order the game detail store's loads so a slower one cannot reinstall a stale identity ([#1679](https://github.com/danielcopper/decky-romm-sync/issues/1679)) ([6679b26](https://github.com/danielcopper/decky-romm-sync/commit/6679b265cfd17cb61ca7f2d874abb86ab911dd91))
* **ui:** stop reporting a slow connection check as "RomM offline" ([#1672](https://github.com/danielcopper/decky-romm-sync/issues/1672)) ([3534f4b](https://github.com/danielcopper/decky-romm-sync/commit/3534f4bb03e900d62267bf8644f1130da2cdf209)), closes [#1670](https://github.com/danielcopper/decky-romm-sync/issues/1670)
* **uninstall:** a removal without a recovery bundle claims by identity, not by content ([#1667](https://github.com/danielcopper/decky-romm-sync/issues/1667)) ([f8436cc](https://github.com/danielcopper/decky-romm-sync/commit/f8436ccfb709ccbf933bd26043ce13302cf98f1d)), closes [#1664](https://github.com/danielcopper/decky-romm-sync/issues/1664)

## [0.30.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.29.0...decky-romm-sync-v0.30.0) (2026-08-03)


### Features

* **assets:** new mark, restructured README, docs palette ([#1566](https://github.com/danielcopper/decky-romm-sync/issues/1566)) ([6d17f8c](https://github.com/danielcopper/decky-romm-sync/commit/6d17f8c25be755009dd338a5c120c500cbee81bc))
* **brand:** new mark — sync arrows around a button diamond ([#1586](https://github.com/danielcopper/decky-romm-sync/issues/1586)) ([756df33](https://github.com/danielcopper/decky-romm-sync/commit/756df3385d4e97106c097d62458bcdbddb3e1781))
* **collections:** add a collection naming mode to keep same-named types separate ([#1569](https://github.com/danielcopper/decky-romm-sync/issues/1569)) ([4e54167](https://github.com/danielcopper/decky-romm-sync/commit/4e541678b5b86c0c3751909360425ded286778cd))
* **collections:** align kind naming with RomM (Standard/Mine) ([c78936b](https://github.com/danielcopper/decky-romm-sync/commit/c78936b48eb06571ce07539778b91002876e17a0))
* **launch:** stop a running game from the game detail page ([#1612](https://github.com/danielcopper/decky-romm-sync/issues/1612)) ([eeb8fdb](https://github.com/danielcopper/decky-romm-sync/commit/eeb8fdbf011d7756ebb9ca330a4f58a60fa4b3d2)), closes [#1587](https://github.com/danielcopper/decky-romm-sync/issues/1587)
* **library:** generalize the franchise collection kind to virtual and sync IGDB collections ([46287bd](https://github.com/danielcopper/decky-romm-sync/commit/46287bd57c3aee86a41db30f417c54d222224043))
* **prune:** add recovery-backed removed game cleanup ([#1577](https://github.com/danielcopper/decky-romm-sync/issues/1577)) ([37fa65b](https://github.com/danielcopper/decky-romm-sync/commit/37fa65b443a8cd35eae0720f3b9b60cc326894aa))
* **saves:** copy a save into another slot ([#1556](https://github.com/danielcopper/decky-romm-sync/issues/1556)) ([8ea893e](https://github.com/danielcopper/decky-romm-sync/commit/8ea893ed647300dac2043186c3349425ce80d028)), closes [#1523](https://github.com/danielcopper/decky-romm-sync/issues/1523)
* **saves:** default new save slots to "autosave" to match Argosy and Grout ([f536663](https://github.com/danielcopper/decky-romm-sync/commit/f536663254b5683731f1548011f2b525dae7bd9c)), closes [#1529](https://github.com/danielcopper/decky-romm-sync/issues/1529)
* **saves:** resolve upload 409s through the gavel native core ([#1518](https://github.com/danielcopper/decky-romm-sync/issues/1518)) ([8774d81](https://github.com/danielcopper/decky-romm-sync/commit/8774d81027ba610cbae087a815b0e926c203e249))
* **ui:** add Own/All collection owner-scope filter with lazy identity ([#1537](https://github.com/danielcopper/decky-romm-sync/issues/1537)) ([236514e](https://github.com/danielcopper/decky-romm-sync/commit/236514e3add18ee136db3f76b6c6b58ebd07354b)), closes [#1532](https://github.com/danielcopper/decky-romm-sync/issues/1532)
* **ui:** confirm text-entry modals with the on-screen keyboard's Enter key ([#1563](https://github.com/danielcopper/decky-romm-sync/issues/1563)) ([a8e0677](https://github.com/danielcopper/decky-romm-sync/commit/a8e06779e2990b3dbb8d5c6d7c9519a8512099a5)), closes [#1562](https://github.com/danielcopper/decky-romm-sync/issues/1562)
* **ui:** make the collections QAM navigable and declutter its panel ([4a0d87c](https://github.com/danielcopper/decky-romm-sync/commit/4a0d87cece8f69649e2227f8a140ea919a2cdf5f))
* **ui:** show Space Required size on uninstalled games before download ([#1395](https://github.com/danielcopper/decky-romm-sync/issues/1395)) ([#1526](https://github.com/danielcopper/decky-romm-sync/issues/1526)) ([a303ba7](https://github.com/danielcopper/decky-romm-sync/commit/a303ba75297389a2db547d4efe0142761abacbc7))


### Bug Fixes

* **errors:** report a definitive 404 as not_found, not server_unreachable ([#1571](https://github.com/danielcopper/decky-romm-sync/issues/1571)) ([50234a5](https://github.com/danielcopper/decky-romm-sync/commit/50234a5d5514c4d39f906beea887a9250292f972))
* **errors:** require a RomM entity answer before a 404 becomes not-found ([#1622](https://github.com/danielcopper/decky-romm-sync/issues/1622)) ([95ad514](https://github.com/danielcopper/decky-romm-sync/commit/95ad514a14ae4c1cb36bedc7ad97f27fcd99e8d9))
* **firmware:** surface an "unmanaged" BIOS status for platforms without registry coverage ([#1531](https://github.com/danielcopper/decky-romm-sync/issues/1531)) ([c626f6d](https://github.com/danielcopper/decky-romm-sync/commit/c626f6db7078f6eb50872acac154c408747b8c64)), closes [#1520](https://github.com/danielcopper/decky-romm-sync/issues/1520)
* **launch:** read running apps only from SteamUIStore ([#1617](https://github.com/danielcopper/decky-romm-sync/issues/1617)) ([9aef5e1](https://github.com/danielcopper/decky-romm-sync/commit/9aef5e1176c8d20eee58eb6cc860d5e9a6da6583)), closes [#1588](https://github.com/danielcopper/decky-romm-sync/issues/1588)
* **launch:** stop only the RetroDECK instance running the pressed game ([#1620](https://github.com/danielcopper/decky-romm-sync/issues/1620)) ([b9d6f0c](https://github.com/danielcopper/decky-romm-sync/commit/b9d6f0c760632db60703395130c1b504b9a15e5a)), closes [#1619](https://github.com/danielcopper/decky-romm-sync/issues/1619)
* **playtime:** re-address the pending outbox when a device heals ([#1636](https://github.com/danielcopper/decky-romm-sync/issues/1636)) ([72496e8](https://github.com/danielcopper/decky-romm-sync/commit/72496e88c2f30010573dbdb3903c08905c0f9c33))
* **saves:** re-register the device when RomM no longer has its id ([#1573](https://github.com/danielcopper/decky-romm-sync/issues/1573)) ([d5b8b56](https://github.com/danielcopper/decky-romm-sync/commit/d5b8b5637ea20416448727731a1e635fc3284e0a))
* **saves:** report a busy save-sync gate as busy, not as an offline server ([#1628](https://github.com/danielcopper/decky-romm-sync/issues/1628)) ([be98159](https://github.com/danielcopper/decky-romm-sync/commit/be981596859fbad94d01364d4ba0b5ceecb87bae)), closes [#1625](https://github.com/danielcopper/decky-romm-sync/issues/1625)
* **session:** scope the lifecycle stop to the session's own app ([#1623](https://github.com/danielcopper/decky-romm-sync/issues/1623)) ([7d8761e](https://github.com/danielcopper/decky-romm-sync/commit/7d8761ecd612bbd497e4e8e49057474603d5b474)), closes [#1621](https://github.com/danielcopper/decky-romm-sync/issues/1621)
* **session:** track one play session per running app ([#1626](https://github.com/danielcopper/decky-romm-sync/issues/1626)) ([889eca5](https://github.com/danielcopper/decky-romm-sync/commit/889eca598eac50e6ee6b3e3cd5def445f1b18f01)), closes [#1624](https://github.com/danielcopper/decky-romm-sync/issues/1624) [#1589](https://github.com/danielcopper/decky-romm-sync/issues/1589)
* **settings:** harden RomM sign-in and consolidate the connection/SteamGridDB UX ([#1565](https://github.com/danielcopper/decky-romm-sync/issues/1565)) ([283134d](https://github.com/danielcopper/decky-romm-sync/commit/283134df6952b2d91ac0a94bd8a14dce7b09bc25)), closes [#1564](https://github.com/danielcopper/decky-romm-sync/issues/1564)
* **sync:** price a Force Full Sync's sibling duplicates as updates, not phantom creates ([#1519](https://github.com/danielcopper/decky-romm-sync/issues/1519)) ([ea54e47](https://github.com/danielcopper/decky-romm-sync/commit/ea54e47e45f34db9c4810a9ac67c022ec3edd149)), closes [#1517](https://github.com/danielcopper/decky-romm-sync/issues/1517)
* **sync:** price the time estimate by composition and separate cover downloads ([#1515](https://github.com/danielcopper/decky-romm-sync/issues/1515)) ([701edd0](https://github.com/danielcopper/decky-romm-sync/commit/701edd0940208a66d029892ba090d9dd9bc91e31)), closes [#1511](https://github.com/danielcopper/decky-romm-sync/issues/1511)
* **sync:** union same-named collections instead of overwriting in finalize ([#1533](https://github.com/danielcopper/decky-romm-sync/issues/1533)) ([fb67d8a](https://github.com/danielcopper/decky-romm-sync/commit/fb67d8a3b17bc2732efe6cca39e38bdf13c8bfea)), closes [#1503](https://github.com/danielcopper/decky-romm-sync/issues/1503)
* **tests:** stop conftest leaking temp dirs and being imported twice ([#1559](https://github.com/danielcopper/decky-romm-sync/issues/1559)) ([e3ecbca](https://github.com/danielcopper/decky-romm-sync/commit/e3ecbca01a945bc6b4f011fe63ebe73af17eee6b))
* **ui:** draw System-page BIOS dividers only between platforms ([#1535](https://github.com/danielcopper/decky-romm-sync/issues/1535)) ([6662280](https://github.com/danielcopper/decky-romm-sync/commit/6662280d9c23d1014bc88fee5fab77a148229473))
* **ui:** latch the coarse progress bar at its run high-water mark so a weight correction can't retract it ([#1525](https://github.com/danielcopper/decky-romm-sync/issues/1525)) ([f67faae](https://github.com/danielcopper/decky-romm-sync/commit/f67faaea9dd61698b2f3f3a1c5c3c38b6738b136)), closes [#1509](https://github.com/danielcopper/decky-romm-sync/issues/1509)
* **ui:** render collections controls before the slow list fetch resolves ([51a333c](https://github.com/danielcopper/decky-romm-sync/commit/51a333ccf1d5f8998b27b15b08d825f085c772d2))
* **version-picker:** disable versions missing from RomM ([#1575](https://github.com/danielcopper/decky-romm-sync/issues/1575)) ([a10e2ab](https://github.com/danielcopper/decky-romm-sync/commit/a10e2ab841556f8aca424adb7fd80437724c8cd9))
* **version-switch:** refuse vanished targets ([#1576](https://github.com/danielcopper/decky-romm-sync/issues/1576)) ([ee40268](https://github.com/danielcopper/decky-romm-sync/commit/ee40268ff1b0d2855727fc24f19411535d30a9e7))

## [0.29.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.28.1...decky-romm-sync-v0.29.0) (2026-07-20)


### Features

* **library:** skip unchanged collections via a completion stamp ([#1502](https://github.com/danielcopper/decky-romm-sync/issues/1502)) ([c25906e](https://github.com/danielcopper/decky-romm-sync/commit/c25906e187e769bc8ddb716a7f9e78c7b89a8304))


### Bug Fixes

* **library:** count skip rows by fetch generation so superseded rows stop blocking ([#1513](https://github.com/danielcopper/decky-romm-sync/issues/1513)) ([ce567c8](https://github.com/danielcopper/decky-romm-sync/commit/ce567c826c79a7f88e422011d37b90e9513648c0))
* **saves:** make wizard legacy migration content-based with a local-save collision decision ([#1498](https://github.com/danielcopper/decky-romm-sync/issues/1498)) ([#1507](https://github.com/danielcopper/decky-romm-sync/issues/1507)) ([0575930](https://github.com/danielcopper/decky-romm-sync/commit/05759306d69abf2c5208cc6828f62100d5002d89))
* **ui:** floor the coarse progress bar at the leading zero-weight units' index share ([#1508](https://github.com/danielcopper/decky-romm-sync/issues/1508)) ([33fb3a7](https://github.com/danielcopper/decky-romm-sync/commit/33fb3a7d1c297b154bb7b58f221fa6b21a3ba475))

## [0.28.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.28.0...decky-romm-sync-v0.28.1) (2026-07-19)


### Bug Fixes

* **saves:** honor RomM's per-device sync-disabled switch as a policy stop ([#1489](https://github.com/danielcopper/decky-romm-sync/issues/1489)) ([#1492](https://github.com/danielcopper/decky-romm-sync/issues/1492)) ([ea38b0b](https://github.com/danielcopper/decky-romm-sync/commit/ea38b0b8d3ba730e164a3424f1791aa8fa6fbb06))
* **saves:** make the legacy bucket fully read-only in the saves tab ([#1478](https://github.com/danielcopper/decky-romm-sync/issues/1478)) ([#1496](https://github.com/danielcopper/decky-romm-sync/issues/1496)) ([8bd01c7](https://github.com/danielcopper/decky-romm-sync/commit/8bd01c7db5acb02a09477eef0e9e4d87f5c39829))
* **saves:** refuse save upload when no device is registered ([#1494](https://github.com/danielcopper/decky-romm-sync/issues/1494)) ([5dacb2a](https://github.com/danielcopper/decky-romm-sync/commit/5dacb2add8972ce030f57244665ab937289a032c))
* **saves:** reject the legacy bucket as a slot switch target ([#1478](https://github.com/danielcopper/decky-romm-sync/issues/1478)) ([#1491](https://github.com/danielcopper/decky-romm-sync/issues/1491)) ([1d84df7](https://github.com/danielcopper/decky-romm-sync/commit/1d84df796473559d85ccdaa1c13f7ad57eea2af7))

## [0.28.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.27.0...decky-romm-sync-v0.28.0) (2026-07-19)


### Features

* **saves:** per-direction counts on the save-sync completion toast ([#1477](https://github.com/danielcopper/decky-romm-sync/issues/1477)) ([b074b26](https://github.com/danielcopper/decky-romm-sync/commit/b074b26274d423e00cb6250d70122dec2ca2afd7))
* **saves:** store the server content_hash as the sync baseline; scheme parity becomes the no-history fallback ([#1469](https://github.com/danielcopper/decky-romm-sync/issues/1469)) ([e285014](https://github.com/danielcopper/decky-romm-sync/commit/e28501450a4da3792042e41ebcb334ea5b13bcc9))
* **ui:** busy-disable danger-zone removals with a spinner and progress counter ([#1451](https://github.com/danielcopper/decky-romm-sync/issues/1451)) ([bb86c86](https://github.com/danielcopper/decky-romm-sync/commit/bb86c867bf4f72598448318e02ba52241b2f60c8))


### Bug Fixes

* **artwork:** fall back to url_cover when the RomM cover asset returns 404 ([#1453](https://github.com/danielcopper/decky-romm-sync/issues/1453)) ([ea26da8](https://github.com/danielcopper/decky-romm-sync/commit/ea26da850fabdc332dd47ac639d5a7853242cb9f))
* **downloads:** keep cleared downloads cleared, and fix cancel-while-paused + lingering cancelled rows ([#1446](https://github.com/danielcopper/decky-romm-sync/issues/1446)) ([6a07017](https://github.com/danielcopper/decky-romm-sync/commit/6a07017d7985406fe3d094c47cd48db8fec641b6))
* **saves:** adopt instead of conflicting when both sides moved to identical content ([#1483](https://github.com/danielcopper/decky-romm-sync/issues/1483)) ([d97958d](https://github.com/danielcopper/decky-romm-sync/commit/d97958dc604f632e5105a9b2e73d8cf4419e6f91))
* **saves:** fall back to plain MD5 when a save sniffs as zip but is unreadable ([#1470](https://github.com/danielcopper/decky-romm-sync/issues/1470)) ([#1474](https://github.com/danielcopper/decky-romm-sync/issues/1474)) ([d786e33](https://github.com/danielcopper/decky-romm-sync/commit/d786e33f2c8b166d6f1103491a693c6f1d3e6472))
* **saves:** feed the kernel RomM's zip-aware content hash, not whole-file MD5 ([#1460](https://github.com/danielcopper/decky-romm-sync/issues/1460)) ([465eff6](https://github.com/danielcopper/decky-romm-sync/commit/465eff69dc7d07aafa11c12536185732463bb86b)), closes [#1457](https://github.com/danielcopper/decky-romm-sync/issues/1457)
* **saves:** harden null-slot isolation via the shared save_in_slot funnel ([#877](https://github.com/danielcopper/decky-romm-sync/issues/877)) ([#1476](https://github.com/danielcopper/decky-romm-sync/issues/1476)) ([3bcf258](https://github.com/danielcopper/decky-romm-sync/commit/3bcf25808c5b2d6b1bb78764121314919a1eba87))
* **saves:** keep the device identity across same-server re-sign-ins ([#1438](https://github.com/danielcopper/decky-romm-sync/issues/1438)) ([d1f7301](https://github.com/danielcopper/decky-romm-sync/commit/d1f7301763929b1424b44dfdebe3e6a87c75d467))
* **saves:** route dedup-to-non-head upload responses to conflict ([#1482](https://github.com/danielcopper/decky-romm-sync/issues/1482)) ([#1485](https://github.com/danielcopper/decky-romm-sync/issues/1485)) ([e707566](https://github.com/danielcopper/decky-romm-sync/commit/e707566c062b9d95b355f9b49d8e4ddf4b15b0fb))
* **saves:** surface the classified reason for failed post-exit syncs and stop the panel's false synced state ([#1440](https://github.com/danielcopper/decky-romm-sync/issues/1440)) ([2159223](https://github.com/danielcopper/decky-romm-sync/commit/215922330b98d4da1ac57cea2c5ccce125360830))
* **sync/ui:** keep run history on Force Full Sync so the last-sync display stays truthful ([#1430](https://github.com/danielcopper/decky-romm-sync/issues/1430)) ([b324dd5](https://github.com/danielcopper/decky-romm-sync/commit/b324dd5187bc4c6897e519d61099b84998fbdab9))
* **sync:** re-apply overview metadata on sync_complete ([#1464](https://github.com/danielcopper/decky-romm-sync/issues/1464)) ([7b60fc9](https://github.com/danielcopper/decky-romm-sync/commit/7b60fc9264cb6c69af818a098a7347aadb5e98f7))
* **ui:** acknowledge an already-synced manual save-sync click with an up-to-date toast ([#1486](https://github.com/danielcopper/decky-romm-sync/issues/1486)) ([#1487](https://github.com/danielcopper/decky-romm-sync/issues/1487)) ([deb78a1](https://github.com/danielcopper/decky-romm-sync/commit/deb78a15918ddcb3312f7c427e6c50d4fb9650f9))
* **ui:** correct enable-save-sync modal claim that only .srm files sync ([#1471](https://github.com/danielcopper/decky-romm-sync/issues/1471)) ([5cab3cc](https://github.com/danielcopper/decky-romm-sync/commit/5cab3cc2eb2ca705fb867d2ac7165b9444098b00)), closes [#1189](https://github.com/danielcopper/decky-romm-sync/issues/1189)
* **ui:** label the legacy/no-slot save bucket "Legacy" instead of "(no slot)" ([#1472](https://github.com/danielcopper/decky-romm-sync/issues/1472)) ([0da0605](https://github.com/danielcopper/decky-romm-sync/commit/0da060518abb106593e300a8403491be0de0d4d1)), closes [#876](https://github.com/danielcopper/decky-romm-sync/issues/876)
* **ui:** pace mass shortcut removals through a shared paced-loop helper ([#1448](https://github.com/danielcopper/decky-romm-sync/issues/1448)) ([a98f4ee](https://github.com/danielcopper/decky-romm-sync/commit/a98f4ee3a0aeccabfa8fbad9774cf1d3c3ba61bf))
* **ui:** pin the fine-detail row height and name the next unit at sync boundaries ([#1435](https://github.com/danielcopper/decky-romm-sync/issues/1435)) ([646a352](https://github.com/danielcopper/decky-romm-sync/commit/646a35239e7dd664b10d38542c3481d7a1699909))
* **ui:** render qam active downloads with the bare progress-bar pattern so titles stop clipping ([#1445](https://github.com/danielcopper/decky-romm-sync/issues/1445)) ([232a02e](https://github.com/danielcopper/decky-romm-sync/commit/232a02ee800363ba86d10c60cba7a065427c4efb))
* **ui:** render the rehydrated download button with the same colors as the live one ([#1447](https://github.com/danielcopper/decky-romm-sync/issues/1447)) ([8064911](https://github.com/danielcopper/decky-romm-sync/commit/8064911d8305eb7d5261973f61baf320798f5b13))
* **ui:** reset default save slot instead of a stale legacy-mode promise ([#1475](https://github.com/danielcopper/decky-romm-sync/issues/1475)) ([97bfa60](https://github.com/danielcopper/decky-romm-sync/commit/97bfa60178ccf79bcb088da77f9ce761f5c11474)), closes [#1473](https://github.com/danielcopper/decky-romm-sync/issues/1473)
* **ui:** show cover-refresh progress instead of a frozen 0/0 ([#1456](https://github.com/danielcopper/decky-romm-sync/issues/1456)) ([#1459](https://github.com/danielcopper/decky-romm-sync/issues/1459)) ([878f19d](https://github.com/danielcopper/decky-romm-sync/commit/878f19dc9ec243f064b83b77e49aad07e328fadb))


### Performance Improvements

* **artwork:** revalidate cached covers with a conditional request instead of re-downloading ([#1455](https://github.com/danielcopper/decky-romm-sync/issues/1455)) ([5580aaa](https://github.com/danielcopper/decky-romm-sync/commit/5580aaac30cff4f6bd26a400e9de713a7aaa7512))
* **saves:** skip the post-upload confirm_download round-trip when the upload response proves is_current ([#1463](https://github.com/danielcopper/decky-romm-sync/issues/1463)) ([66e564a](https://github.com/danielcopper/decky-romm-sync/commit/66e564a720c4011218087efab30475fd715a92ec))

## [0.27.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.26.1...decky-romm-sync-v0.27.0) (2026-07-16)


### Features

* **artwork:** apply sync covers via SetCustomArtworkForApp under the budget gate ([#1394](https://github.com/danielcopper/decky-romm-sync/issues/1394)) ([39361fb](https://github.com/danielcopper/decky-romm-sync/commit/39361fb2298626357b5216f62517bd121082072e))
* **artwork:** user-triggered cleanup of orphaned grid images ([#1403](https://github.com/danielcopper/decky-romm-sync/issues/1403)) ([5e84f60](https://github.com/danielcopper/decky-romm-sync/commit/5e84f604c9e865d9b76903676514e1471ec995e6))
* **scale:** chunked durable sync apply and large-library hardening ([#1380](https://github.com/danielcopper/decky-romm-sync/issues/1380)) ([470506f](https://github.com/danielcopper/decky-romm-sync/commit/470506f2aed2d7de07c0c26447cdc46aed498578))
* **sync:** delta-restricted apply — resumes skip applied items for real ([#1396](https://github.com/danielcopper/decky-romm-sync/issues/1396)) ([c0527e4](https://github.com/danielcopper/decky-romm-sync/commit/c0527e47be28d7adb38feee970e634f01c6bfc9f))
* **sync:** make time estimates skip-aware and finish the estimate surfaces ([#1402](https://github.com/danielcopper/decky-romm-sync/issues/1402)) ([e354226](https://github.com/danielcopper/decky-romm-sync/commit/e3542268946b3bfe0affae86319aedee36cb0f18))
* **sync:** session memory budget — measure, warn, pause and resume before Steam's renderer cliff ([#1392](https://github.com/danielcopper/decky-romm-sync/issues/1392)) ([1ba03ee](https://github.com/danielcopper/decky-romm-sync/commit/1ba03ee649a07177caa5aa740667777ffa861fd8))
* **ui:** advance the sync bar through fetch and cover sub-phases without backwards jumps ([#1410](https://github.com/danielcopper/decky-romm-sync/issues/1410)) ([acf7917](https://github.com/danielcopper/decky-romm-sync/commit/acf79178d8f21a98c2a6d350fe3c9203b4a312b3))


### Bug Fixes

* **artwork:** invalidate the per-rom cover cache on server-side cover changes ([#1401](https://github.com/danielcopper/decky-romm-sync/issues/1401)) ([be6ed13](https://github.com/danielcopper/decky-romm-sync/commit/be6ed1371f000f5f66d309f84cf7b2643e159902))
* **danger-zone:** remove live-scanned orphan shortcuts in remove-all and re-count after settle ([#1408](https://github.com/danielcopper/decky-romm-sync/issues/1408)) ([d336fc8](https://github.com/danielcopper/decky-romm-sync/commit/d336fc8036dbd06dc6e394c1349e838925ffb768))
* **sync:** adopt orphan shortcuts by exe ownership and name instead of creating duplicates ([#1411](https://github.com/danielcopper/decky-romm-sync/issues/1411)) ([c399334](https://github.com/danielcopper/decky-romm-sync/commit/c39933444d183ec0e9ea2064630577878754f8fa))
* **sync:** count delta-skipped roms in the processed-games numerator ([#1405](https://github.com/danielcopper/decky-romm-sync/issues/1405)) ([6106a5c](https://github.com/danielcopper/decky-romm-sync/commit/6106a5c78be9ffa0b3b89dd0c3f0cfb6f51986b4))
* **sync:** count rebinding platforms correctly in the preview platform diff ([#1418](https://github.com/danielcopper/decky-romm-sync/issues/1418)) ([024c904](https://github.com/danielcopper/decky-romm-sync/commit/024c904d8da9c307c84602e657d3247266bf3a9e))
* **sync:** make late-ack recovery reachable via an abandoned-chunk stash ([#1409](https://github.com/danielcopper/decky-romm-sync/issues/1409)) ([88abb37](https://github.com/danielcopper/decky-romm-sync/commit/88abb376b57f81b6bad66c2712619ca0d5fb8b33))
* **sync:** price grandfathered sibling groups per bound duplicate in estimates ([#1404](https://github.com/danielcopper/decky-romm-sync/issues/1404)) ([c2acb3b](https://github.com/danielcopper/decky-romm-sync/commit/c2acb3ba6167a563f9b891bff8a8f8746c887b73))
* **sync:** refuse danger-zone removals while a sync run is in flight ([#1398](https://github.com/danielcopper/decky-romm-sync/issues/1398)) ([0520634](https://github.com/danielcopper/decky-romm-sync/commit/0520634bf5e176e3200b198b9b14a069b3601387))
* **sync:** run the apply pipeline for unstamped platforms so recovery re-stamps and the run status heals ([#1421](https://github.com/danielcopper/decky-romm-sync/issues/1421)) ([092fcf1](https://github.com/danielcopper/decky-romm-sync/commit/092fcf187a0bbf8a2b3763feadab864c7b211f9f))
* **sync:** surface cover-only changes in the preview and apply them ([#1406](https://github.com/danielcopper/decky-romm-sync/issues/1406)) ([0b01726](https://github.com/danielcopper/decky-romm-sync/commit/0b017266dd5abc36e957eccd16c939cc00c5126b))
* **ui:** constrain qam loading spinners to a shared small inline pattern ([#1419](https://github.com/danielcopper/decky-romm-sync/issues/1419)) ([3f737fe](https://github.com/danielcopper/decky-romm-sync/commit/3f737feac6c70330824246d76c20ca0d4476903d))
* **ui:** gate collapsed platform counts on the completion stamp ([#1413](https://github.com/danielcopper/decky-romm-sync/issues/1413)) ([0372fe8](https://github.com/danielcopper/decky-romm-sync/commit/0372fe8a862a105f1455d99c7034e83b3a7635ae))
* **ui:** keep sync fine-detail rows mounted across unit boundaries ([#1420](https://github.com/danielcopper/decky-romm-sync/issues/1420)) ([eea8196](https://github.com/danielcopper/decky-romm-sync/commit/eea81966fdfd3f9f2fffb457a0b509901dd1cbe0))
* **ui:** make the qam sync panel gamepad-navigable and compact its layout ([#1393](https://github.com/danielcopper/decky-romm-sync/issues/1393)) ([47f052b](https://github.com/danielcopper/decky-romm-sync/commit/47f052b004833793d52b74fc507201ecfa6c8c5c))
* **ui:** say interrupted in the sync summary and use the planned total ([#1399](https://github.com/danielcopper/decky-romm-sync/issues/1399)) ([0b38ed9](https://github.com/danielcopper/decky-romm-sync/commit/0b38ed92bb467140ad56b397e3d916e2820aba5e))
* **ui:** show the qam sync status smaller and green on success and keep it visible longer ([#1422](https://github.com/danielcopper/decky-romm-sync/issues/1422)) ([0dee17c](https://github.com/danielcopper/decky-romm-sync/commit/0dee17c1de8609b121dbf6d2bf78ea62eb9b355f))

## [0.26.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.26.0...decky-romm-sync-v0.26.1) (2026-07-10)


### Bug Fixes

* **library:** component-based sibling group keys with canonical-source agreement ([#1369](https://github.com/danielcopper/decky-romm-sync/issues/1369)) ([5f8715b](https://github.com/danielcopper/decky-romm-sync/commit/5f8715b5367bca85c984e9494ffa94168fc1d0bd))

## [0.26.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.25.0...decky-romm-sync-v0.26.0) (2026-07-09)


### Features

* **auth:** add api-token sign-in for OIDC users ([#1333](https://github.com/danielcopper/decky-romm-sync/issues/1333)) ([407db78](https://github.com/danielcopper/decky-romm-sync/commit/407db78cb9c189ec357a28e8832675654b7a11ca))
* **auth:** request roms.user.read scope for native play-session reads ([#1280](https://github.com/danielcopper/decky-romm-sync/issues/1280)) ([3043cb5](https://github.com/danielcopper/decky-romm-sync/commit/3043cb597fa7c65906803db5de935d7d833ac937))
* **auth:** sign in with a RomM pairing code ([#1335](https://github.com/danielcopper/decky-romm-sync/issues/1335)) ([061bf36](https://github.com/danielcopper/decky-romm-sync/commit/061bf3600b56bf0b331b9d3cb450314d3554a392))
* **auth:** sign out and signed-in connection actions ([#1336](https://github.com/danielcopper/decky-romm-sync/issues/1336)) ([c544ef1](https://github.com/danielcopper/decky-romm-sync/commit/c544ef155244d2bc0c2def5c608ad14301b5aaf6))
* **launch:** resolve emulator defaults live from es_systems ([#1305](https://github.com/danielcopper/decky-romm-sync/issues/1305)) ([8a2724f](https://github.com/danielcopper/decky-romm-sync/commit/8a2724f540fa8b9e3263009fb0b7b45663950688))
* **launch:** state-aware Resume button for an already-running game ([#1315](https://github.com/danielcopper/decky-romm-sync/issues/1315)) ([70e7c4a](https://github.com/danielcopper/decky-romm-sync/commit/70e7c4a10743a08dcd881e3afac9e31799584541))
* **library:** capture rom version metadata and sibling group key ([#1304](https://github.com/danielcopper/decky-romm-sync/issues/1304)) ([350cc7e](https://github.com/danielcopper/decky-romm-sync/commit/350cc7e25d48a9bf21e09dbe6fd4a3f7afa613ff))
* **library:** guarded version switching for downloaded games ([#1344](https://github.com/danielcopper/decky-romm-sync/issues/1344)) ([5cb1d67](https://github.com/danielcopper/decky-romm-sync/commit/5cb1d67292049f4115dfe407a7044c0d54cf8065))
* **library:** one steam shortcut per sibling group with deterministic binding ([#1337](https://github.com/danielcopper/decky-romm-sync/issues/1337)) ([1e61bec](https://github.com/danielcopper/decky-romm-sync/commit/1e61becca3a424536737eff9cfbb40b4541be815))
* **playtime:** adopt RomM native play-session ingest (ADR-0018) ([#1281](https://github.com/danielcopper/decky-romm-sync/issues/1281)) ([b5936bc](https://github.com/danielcopper/decky-romm-sync/commit/b5936bc3a00deb611417e8ee56fe075a770260aa))
* **playtime:** restore session_count and last_played from native play sessions ([#1288](https://github.com/danielcopper/decky-romm-sync/issues/1288)) ([f8f39b3](https://github.com/danielcopper/decky-romm-sync/commit/f8f39b35e6d457b659ceef4198598217fb5d189b))
* **ui:** show last played from restored playtime data ([#1300](https://github.com/danielcopper/decky-romm-sync/issues/1300)) ([39edeac](https://github.com/danielcopper/decky-romm-sync/commit/39edeac13486f8100df743b0a99cdd9cc49f6189))
* **ui:** version picker as a standalone game-detail control ([#1343](https://github.com/danielcopper/decky-romm-sync/issues/1343)) ([c9b68d0](https://github.com/danielcopper/decky-romm-sync/commit/c9b68d0a0fbf88245926e365fafa30e1223c816f))


### Bug Fixes

* **artwork:** cache covers per rom so version picker thumbnails persist per version ([#1357](https://github.com/danielcopper/decky-romm-sync/issues/1357)) ([4261a7d](https://github.com/danielcopper/decky-romm-sync/commit/4261a7dfe7562940500240a7dda11c5a504713b1))
* **connection:** harden version gate against non-string SYSTEM.VERSION ([#1284](https://github.com/danielcopper/decky-romm-sync/issues/1284)) ([f29f2f9](https://github.com/danielcopper/decky-romm-sync/commit/f29f2f9b25917806ea02baaedfe0e0eccb657f4b))
* **cores:** resolve active core outside the open UoW ([#1283](https://github.com/danielcopper/decky-romm-sync/issues/1283)) ([ac1757e](https://github.com/danielcopper/decky-romm-sync/commit/ac1757e5990671492b4ae1e549e4dd0c54828a0d)), closes [#1047](https://github.com/danielcopper/decky-romm-sync/issues/1047) [#1134](https://github.com/danielcopper/decky-romm-sync/issues/1134)
* **downloads:** name multi-file extract dir from the ROM identity, not files[0] ([#1307](https://github.com/danielcopper/decky-romm-sync/issues/1307)) ([b5e82e0](https://github.com/danielcopper/decky-romm-sync/commit/b5e82e085b827c5f26fd2862f7b5fcdcb20e04db))
* **launch:** bake the game folder as the PS3 launch target ([#1302](https://github.com/danielcopper/decky-romm-sync/issues/1302)) ([ed00f88](https://github.com/danielcopper/decky-romm-sync/commit/ed00f882dc462dd18f35941cae0b0c2b389d0416))
* **library:** reset kept shortcut launch_options after bulk uninstall ([#1146](https://github.com/danielcopper/decky-romm-sync/issues/1146)) ([#1285](https://github.com/danielcopper/decky-romm-sync/issues/1285)) ([397e122](https://github.com/danielcopper/decky-romm-sync/commit/397e122c7be5c069ef9c80bbb2614848cd4dc54c))
* **library:** stop classifying the derived platform_name (permanent preview delta) ([#1306](https://github.com/danielcopper/decky-romm-sync/issues/1306)) ([7d8a2b8](https://github.com/danielcopper/decky-romm-sync/commit/7d8a2b8ede5f7282a208b920f9693fe7ec7ed7f3)), closes [#1292](https://github.com/danielcopper/decky-romm-sync/issues/1292)
* **migration:** chain pending homes so repeated moves never strand files ([#1282](https://github.com/danielcopper/decky-romm-sync/issues/1282)) ([80d584b](https://github.com/danielcopper/decky-romm-sync/commit/80d584bee5a2503a62826191a799d84992a6ffee))
* **playtime:** adopt orphaned session after plugin reload ([#1289](https://github.com/danielcopper/decky-romm-sync/issues/1289)) ([968aab1](https://github.com/danielcopper/decky-romm-sync/commit/968aab1f77bb77f031cb873a1684443877c3341c))
* **playtime:** drain server-rejected play sessions instead of retrying forever ([#1310](https://github.com/danielcopper/decky-romm-sync/issues/1310)) ([5d6e925](https://github.com/danielcopper/decky-romm-sync/commit/5d6e92570528d973c35b754619071c44ffd19136))
* **playtime:** exclude suspend time via the monotonic clock ([#1316](https://github.com/danielcopper/decky-romm-sync/issues/1316)) ([a34dfb9](https://github.com/danielcopper/decky-romm-sync/commit/a34dfb98c0c15f16446387e33d5a8875db97dd30))
* **playtime:** register renamed suspend hooks + robust session adoption ([#1308](https://github.com/danielcopper/decky-romm-sync/issues/1308)) ([4b2db57](https://github.com/danielcopper/decky-romm-sync/commit/4b2db57558bf64321b3c2ba84d815412a013e173))
* **playtime:** sub-second sessions poison the whole ingest batch → 422 retry loop ([#1314](https://github.com/danielcopper/decky-romm-sync/issues/1314)) ([5a7b3c9](https://github.com/danielcopper/decky-romm-sync/commit/5a7b3c9e4e9e52b66d33197206a10bd63d3abc05))
* **settings:** purge retired romm_user/romm_pass keys from settings.json ([#1278](https://github.com/danielcopper/decky-romm-sync/issues/1278)) ([bbc3eec](https://github.com/danielcopper/decky-romm-sync/commit/bbc3eec2548ee829e92c93f6bd7e98d2a292254d))
* **ui:** disable cross-group versions in picker and make switch failure toasts readable ([#1361](https://github.com/danielcopper/decky-romm-sync/issues/1361)) ([b8ea414](https://github.com/danielcopper/decky-romm-sync/commit/b8ea4141f89540ef6b166234203345b83cf9eeeb))
* **ui:** hide Apply when the sync preview has no real collection delta ([#1287](https://github.com/danielcopper/decky-romm-sync/issues/1287)) ([4085def](https://github.com/danielcopper/decky-romm-sync/commit/4085def80064b08fb363edf9ff691021c0bb68c1))
* **ui:** live RomM connection state with offline fast paths, recovery, and switch-flow polish ([#1347](https://github.com/danielcopper/decky-romm-sync/issues/1347)) ([f8f60ac](https://github.com/danielcopper/decky-romm-sync/commit/f8f60ac1798ee070cc412847f5cb33c25d6f4d51))
* **ui:** prevent stale sgdb artwork apply from overwriting a newer one ([#1358](https://github.com/danielcopper/decky-romm-sync/issues/1358)) ([6f832ee](https://github.com/danielcopper/decky-romm-sync/commit/6f832ee876597b0db4a435e3e67c8b096bca84b3))
* **ui:** refresh game-detail ROM File section on download_complete ([#1342](https://github.com/danielcopper/decky-romm-sync/issues/1342)) ([10182a0](https://github.com/danielcopper/decky-romm-sync/commit/10182a0df0e4d4ad5efdde5b138ac97ca2d6839b)), closes [#1340](https://github.com/danielcopper/decky-romm-sync/issues/1340)
* **ui:** register new shortcuts as romm-owned at unit-ack time ([#1338](https://github.com/danielcopper/decky-romm-sync/issues/1338)) ([3a68a2e](https://github.com/danielcopper/decky-romm-sync/commit/3a68a2e9fc687ad1c05e398ab10aafe9c8176ad2))
* **ui:** require would-be group key match for server-only siblings in picker and switch ([#1363](https://github.com/danielcopper/decky-romm-sync/issues/1363)) ([7cf4205](https://github.com/danielcopper/decky-romm-sync/commit/7cf42056a430dd64f149ac3b3b679e73d80a84b1))
* **ui:** surface backend bootstrap failure instead of eternal "Checking…" ([#1286](https://github.com/danielcopper/decky-romm-sync/issues/1286)) ([7dc03c0](https://github.com/danielcopper/decky-romm-sync/commit/7dc03c0e6f7d43f228d9b548bd0a9cd8f2407437))

## [0.25.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.24.2...decky-romm-sync-v0.25.0) (2026-07-02)


### ⚠ BREAKING CHANGES

* **saves:** legacy slot:null confirmation is retired. Migration 005 un-confirms any ROM previously confirmed in legacy mode — no save data is deleted — and the first-sync wizard reappears to pick a named slot.
* **connection:** The plugin now requires a RomM server running 4.9.0 or newer. Servers on 4.8.x are rejected at connection time and the plugin stays inert until the server is upgraded. Update your RomM server to 4.9.0 or newer before updating the plugin.

### Features

* add support for alpha and beta romm server versions ([#1272](https://github.com/danielcopper/decky-romm-sync/issues/1272)) ([f6323ad](https://github.com/danielcopper/decky-romm-sync/commit/f6323ad0c43d5405855cbc8994554513c6ff47c4))
* **connection:** require RomM 4.9.0 (drop 4.8.x support) ([#1259](https://github.com/danielcopper/decky-romm-sync/issues/1259)) ([cbe44fb](https://github.com/danielcopper/decky-romm-sync/commit/cbe44fb41b1bd4a466db3693030e4f8d3775f402))
* **saves:** device-level save-sync serialization gate ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234) phase 2a) ([#1265](https://github.com/danielcopper/decky-romm-sync/issues/1265)) ([ec06332](https://github.com/danielcopper/decky-romm-sync/commit/ec06332d1849f4e24df246c926967b44512cc15e))
* **saves:** drive sync from RomM negotiate ops for non-legacy slots ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234) phase 2b/2c) ([#1266](https://github.com/danielcopper/decky-romm-sync/issues/1266)) ([0b745af](https://github.com/danielcopper/decky-romm-sync/commit/0b745af9051e0df7cbab50dc9e15609c875d17aa))
* **saves:** negotiate inventory builder from confirmed-slot saves ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234) phase 1c) ([#1264](https://github.com/danielcopper/decky-romm-sync/issues/1264)) ([345655b](https://github.com/danielcopper/decky-romm-sync/commit/345655b6cdc9b84952fa39b205ddfeca8c957ba0))
* **saves:** negotiate-sync adapter surface + wire schemas ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234) phase 1a) ([#1261](https://github.com/danielcopper/decky-romm-sync/issues/1261)) ([08acb9a](https://github.com/danielcopper/decky-romm-sync/commit/08acb9a088cbf3ca0ddf433d811f1b40187642ed))
* **saves:** zip-aware content_hash matching RomM's per-entry scheme ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234) phase 1b) ([#1260](https://github.com/danielcopper/decky-romm-sync/issues/1260)) ([9d38e8d](https://github.com/danielcopper/decky-romm-sync/commit/9d38e8ded666ca26d05b1bb187bfcadd3a5deb78))


### Bug Fixes

* **ci:** enforce deliberate version ceilings in Renovate + document where versions live ([#1253](https://github.com/danielcopper/decky-romm-sync/issues/1253)) ([1d6639b](https://github.com/danielcopper/decky-romm-sync/commit/1d6639b901273986c6b8d796626a9876e900dfdb))
* **ci:** pin denoland/setup-deno comment to v2.0.4 to clear Renovate digest warning ([#1233](https://github.com/danielcopper/decky-romm-sync/issues/1233)) ([734c257](https://github.com/danielcopper/decky-romm-sync/commit/734c25787143432a15d2af7fc6b825e229c9d1e2))
* **ci:** use uv --output-file= so Renovate can recompile the locks ([#1231](https://github.com/danielcopper/decky-romm-sync/issues/1231)) ([38d14e1](https://github.com/danielcopper/decky-romm-sync/commit/38d14e16dedf71213b2c0f1b063f8f8dcc930947))
* **deps:** prune 5 obsolete pnpm overrides ([#1255](https://github.com/danielcopper/decky-romm-sync/issues/1255)) ([e5a2d4d](https://github.com/danielcopper/decky-romm-sync/commit/e5a2d4d44285d2b6a74593f58d1c889c889a2ed3))
* **saves:** client-authoritative conflict detection over negotiate ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234)) ([#1277](https://github.com/danielcopper/decky-romm-sync/issues/1277)) ([52cfc54](https://github.com/danielcopper/decky-romm-sync/commit/52cfc54baa69b4248df69afbe26bab9af91f8641))
* **saves:** drop foreign-rom negotiate ops in dispatch_negotiate_ops ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234)) ([#1268](https://github.com/danielcopper/decky-romm-sync/issues/1268)) ([9bfeb59](https://github.com/danielcopper/decky-romm-sync/commit/9bfeb596d44844aa1be490684e5646db5c0ee6fd))
* **saves:** forget device id on server-origin change ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234) phase 0a) ([#1258](https://github.com/danielcopper/decky-romm-sync/issues/1258)) ([78eb8f3](https://github.com/danielcopper/decky-romm-sync/commit/78eb8f362f1ed35314f657bea622c54e3efdf4dc))
* **saves:** log dispatch-action sync errors ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234)) ([#1269](https://github.com/danielcopper/decky-romm-sync/issues/1269)) ([c932937](https://github.com/danielcopper/decky-romm-sync/commit/c93293717f7e7fc60c61fad808cef781b1325258))
* **saves:** resolve canonical local target in dispatch_negotiate_ops ([#1234](https://github.com/danielcopper/decky-romm-sync/issues/1234)) ([#1271](https://github.com/danielcopper/decky-romm-sync/issues/1271)) ([e50d3bd](https://github.com/danielcopper/decky-romm-sync/commit/e50d3bd860eae977d1086796223426680cda956f))

## [0.24.2](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.24.1...decky-romm-sync-v0.24.2) (2026-06-27)


### Bug Fixes

* **saves:** cap .romm-backup growth and avoid same-second backup collisions ([#974](https://github.com/danielcopper/decky-romm-sync/issues/974)) ([#1217](https://github.com/danielcopper/decky-romm-sync/issues/1217)) ([580c756](https://github.com/danielcopper/decky-romm-sync/commit/580c756840287ba9549c1dd2b63e608323cd5baa))
* **saves:** send autocleanup_limit on save upload so the setting caps retained versions ([#1060](https://github.com/danielcopper/decky-romm-sync/issues/1060)) ([#1218](https://github.com/danielcopper/decky-romm-sync/issues/1218)) ([9882d7d](https://github.com/danielcopper/decky-romm-sync/commit/9882d7d4a6583bdee5c77cab5b9f3f19acb89080))

## [0.24.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.24.0...decky-romm-sync-v0.24.1) (2026-06-27)


### Bug Fixes

* **sync:** single-owner run lifecycle — rapid Sync/Cancel no longer corrupts state ([#1202](https://github.com/danielcopper/decky-romm-sync/issues/1202)) ([#1209](https://github.com/danielcopper/decky-romm-sync/issues/1209)) ([c7d6020](https://github.com/danielcopper/decky-romm-sync/commit/c7d602040591f1342ccf48ea15163f1af381796e))

## [0.24.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.23.0...decky-romm-sync-v0.24.0) (2026-06-26)


### Features

* route PS2/PS3/etc... games to standalone emulators ([#1208](https://github.com/danielcopper/decky-romm-sync/issues/1208)) ([c028a02](https://github.com/danielcopper/decky-romm-sync/commit/c028a02400ed7e40cffb6c03df0f417ae9f607e5))


### Bug Fixes

* **dev:** drop stale root-level defaults snapshots on deploy ([#1211](https://github.com/danielcopper/decky-romm-sync/issues/1211)) ([cc721fc](https://github.com/danielcopper/decky-romm-sync/commit/cc721fcc3137f47eb0c6681e352df59f13e639b9))
* **library:** reconcile Steam-UI-deleted shortcuts by unbinding dead appIds at sync start ([#1197](https://github.com/danielcopper/decky-romm-sync/issues/1197)) ([23d3336](https://github.com/danielcopper/decky-romm-sync/commit/23d3336dcccbe4fd6a8cf0c889220ff6964bdaa8))
* **plugin:** remove the inert _root flag from plugin.json ([#1187](https://github.com/danielcopper/decky-romm-sync/issues/1187)) ([0e753eb](https://github.com/danielcopper/decky-romm-sync/commit/0e753eb36b9fcb9be4f30ccb950477ecafd23a71)), closes [#1157](https://github.com/danielcopper/decky-romm-sync/issues/1157)
* **saves:** classify heartbeat and registration errors instead of masking as offline ([#1191](https://github.com/danielcopper/decky-romm-sync/issues/1191)) ([ea4ffcf](https://github.com/danielcopper/decky-romm-sync/commit/ea4ffcfb54e485da7e1428fcf0e4b4fe2795a1b7))
* **saves:** gate sync_all_saves on slot confirmation to avoid auto-uploading unconfigured ROMs ([#1195](https://github.com/danielcopper/decky-romm-sync/issues/1195)) ([e45c98e](https://github.com/danielcopper/decky-romm-sync/commit/e45c98e35af334244229bf6945eb94e4543e504f)), closes [#1055](https://github.com/danielcopper/decky-romm-sync/issues/1055)
* **saves:** roll back the in-memory device_name on a failed settings persist ([#1194](https://github.com/danielcopper/decky-romm-sync/issues/1194)) ([44b352b](https://github.com/danielcopper/decky-romm-sync/commit/44b352b23912b51314f2d70c84306724d9782724))
* **sync:** scope cancel_sync to the active run so a stale cancel can't abort a fresh sync ([#1200](https://github.com/danielcopper/decky-romm-sync/issues/1200)) ([c6a7f47](https://github.com/danielcopper/decky-romm-sync/commit/c6a7f475b27dc2e62b634ec86352d8b1fe8dd514))
* **sync:** validate run/unit identity on unit-result acks and stop sending after cancel ([#1196](https://github.com/danielcopper/decky-romm-sync/issues/1196)) ([5b17f59](https://github.com/danielcopper/decky-romm-sync/commit/5b17f598eea457673441e7607f3113d0641f5b21))
* **ui:** apply RomM overview metadata with readiness retry ([#1203](https://github.com/danielcopper/decky-romm-sync/issues/1203)) ([#1206](https://github.com/danielcopper/decky-romm-sync/issues/1206)) ([8142a61](https://github.com/danielcopper/decky-romm-sync/commit/8142a6149a4b2edaae3148b6166149944c8f9848))

## [0.23.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.22.1...decky-romm-sync-v0.23.0) (2026-06-25)


### Features

* **downloads:** pause/resume downloads — resumable single-file, Cloudflare-aware ([#1126](https://github.com/danielcopper/decky-romm-sync/issues/1126)) ([1774db4](https://github.com/danielcopper/decky-romm-sync/commit/1774db419dbcb09aca243761b05570398b5a52c7))
* **launch:** add multi-disc disc picker ([#865](https://github.com/danielcopper/decky-romm-sync/issues/865)) ([#1135](https://github.com/danielcopper/decky-romm-sync/issues/1135)) ([8653242](https://github.com/danielcopper/decky-romm-sync/commit/8653242f58868d8f5d62fb120968f630474b44da))
* **saves:** launch-gate funnel — one shared gate for all gaming-mode launches ([#1051](https://github.com/danielcopper/decky-romm-sync/issues/1051)) ([#1149](https://github.com/danielcopper/decky-romm-sync/issues/1149)) ([a4d9d4b](https://github.com/danielcopper/decky-romm-sync/commit/a4d9d4be48b8df95a2fce43f6fdeaf97af7fec2d))


### Bug Fixes

* **build:** always chown the deploy dir recursively before syncing files ([#1127](https://github.com/danielcopper/decky-romm-sync/issues/1127)) ([ee86420](https://github.com/danielcopper/decky-romm-sync/commit/ee86420b4ec7ac7ec353172e231250d3eff8c3ed))
* **deps:** bump vulnerable transitive dev-deps to patched versions ([#1139](https://github.com/danielcopper/decky-romm-sync/issues/1139)) ([a1aa7d5](https://github.com/danielcopper/decky-romm-sync/commit/a1aa7d59f243d368a727198b80e8519fd4f80559))
* **dev:** reset plugin-dir ownership in dev's tty shell, not the piped deploy sub-run ([#1137](https://github.com/danielcopper/decky-romm-sync/issues/1137)) ([170fa8e](https://github.com/danielcopper/decky-romm-sync/commit/170fa8ea762c5cacec660a70bd3020ab0ef37fe1))
* **downloads:** gate .m3u on ES-DE's per-system extension list ([#1111](https://github.com/danielcopper/decky-romm-sync/issues/1111)) ([#1128](https://github.com/danielcopper/decky-romm-sync/issues/1128)) ([88ee9ad](https://github.com/danielcopper/decky-romm-sync/commit/88ee9adafb6404909895f2fad164be0b892c54db))
* **downloads:** show extraction progress + Steam-native cancel controls ([#1129](https://github.com/danielcopper/decky-romm-sync/issues/1129)) ([69a7e91](https://github.com/danielcopper/decky-romm-sync/commit/69a7e9128e071045156872950ab802b4bee4b6a6))
* **downloads:** wave 1 cancel/cleanup cluster — data loss, transfer-stop, concurrency, UI ([a12128d](https://github.com/danielcopper/decky-romm-sync/commit/a12128d17366839d462ffb8003addf96c4483702))
* **library:** re-confirm launch_options after a sync to heal skipped-platform drift ([#1151](https://github.com/danielcopper/decky-romm-sync/issues/1151)) ([#1162](https://github.com/danielcopper/decky-romm-sync/issues/1162)) ([8d23881](https://github.com/danielcopper/decky-romm-sync/commit/8d2388131be82734967d6fe7c6c8379b434738d3))
* **library:** re-confirm launch_options before a Play-button launch ([#1150](https://github.com/danielcopper/decky-romm-sync/issues/1150)) ([#1160](https://github.com/danielcopper/decky-romm-sync/issues/1160)) ([57da53b](https://github.com/danielcopper/decky-romm-sync/commit/57da53b1f9567d51100045742d9f88bbbec5175a))
* **library:** re-confirm launch_options on the watcher relaunch path too ([#1152](https://github.com/danielcopper/decky-romm-sync/issues/1152)) ([#1164](https://github.com/danielcopper/decky-romm-sync/issues/1164)) ([1bb8b96](https://github.com/danielcopper/decky-romm-sync/commit/1bb8b96c617c271f41b130eba8b4e14659719e84))
* **library:** reconcile drifted launch_options at startup ([#1043](https://github.com/danielcopper/decky-romm-sync/issues/1043)) ([#1153](https://github.com/danielcopper/decky-romm-sync/issues/1153)) ([495ebde](https://github.com/danielcopper/decky-romm-sync/commit/495ebdea21233fcd15ad2915caaa961cc5a460cf))
* **library:** reset shortcut launch_options to the uninstalled placeholder on uninstall ([#1051](https://github.com/danielcopper/decky-romm-sync/issues/1051)) ([#1145](https://github.com/danielcopper/decky-romm-sync/issues/1145)) ([9d60cd0](https://github.com/danielcopper/decky-romm-sync/commit/9d60cd032ef18ff2b9f778666667656f37cb887f))
* **library:** resolve relaunch options outside the read UoW to avoid a deadlock ([#1154](https://github.com/danielcopper/decky-romm-sync/issues/1154)) ([#1155](https://github.com/danielcopper/decky-romm-sync/issues/1155)) ([8b3c830](https://github.com/danielcopper/decky-romm-sync/commit/8b3c830773ce3c1bbbfe690ecbce8417146a6326))
* **saves:** check confirmSlotChoice success in the automated setup paths ([#1009](https://github.com/danielcopper/decky-romm-sync/issues/1009)) ([#1141](https://github.com/danielcopper/decky-romm-sync/issues/1141)) ([c8bfb25](https://github.com/danielcopper/decky-romm-sync/commit/c8bfb2509d7c56f92595e1781691aaf4d920c12d))
* **saves:** order save versions chronologically + persist rollback preflight on raise ([#1014](https://github.com/danielcopper/decky-romm-sync/issues/1014), [#1012](https://github.com/danielcopper/decky-romm-sync/issues/1012)) ([#1130](https://github.com/danielcopper/decky-romm-sync/issues/1130)) ([08dab0f](https://github.com/danielcopper/decky-romm-sync/commit/08dab0fadde876a23bb2130577a1e2439f12ff5f))
* **saves:** skip launch-gate conflict round-trip when save sync is disabled ([#1056](https://github.com/danielcopper/decky-romm-sync/issues/1056)) ([#1138](https://github.com/danielcopper/decky-romm-sync/issues/1138)) ([58be248](https://github.com/danielcopper/decky-romm-sync/commit/58be248c03da49284f534673a08c93445ae4bdc0))
* **saves:** surface pre-launch and resolve-conflict failures without an errors array ([#1050](https://github.com/danielcopper/decky-romm-sync/issues/1050)) ([#1142](https://github.com/danielcopper/decky-romm-sync/issues/1142)) ([b2f1dc2](https://github.com/danielcopper/decky-romm-sync/commit/b2f1dc2ec9e5a94e80a78c3584e5a6d616f43229))
* **sync:** finalize sync state on cancel during a unit's fetch phase ([#1035](https://github.com/danielcopper/decky-romm-sync/issues/1035)) ([#1131](https://github.com/danielcopper/decky-romm-sync/issues/1131)) ([4770855](https://github.com/danielcopper/decky-romm-sync/commit/4770855e00971f2f5851a07ceac9ad8ce2f209fd))

## [0.22.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.22.0...decky-romm-sync-v0.22.1) (2026-06-20)


### Bug Fixes

* **library:** materialize full enabled-platforms map so one un-toggle never disables others ([#1108](https://github.com/danielcopper/decky-romm-sync/issues/1108)) ([db6f889](https://github.com/danielcopper/decky-romm-sync/commit/db6f889b21ef49c477382fd26c349271f0906cb1))
* **saves:** gate the in-place PUT against 0-byte / truncated local saves ([#1062](https://github.com/danielcopper/decky-romm-sync/issues/1062)) ([#1107](https://github.com/danielcopper/decky-romm-sync/issues/1107)) ([f11d7aa](https://github.com/danielcopper/decky-romm-sync/commit/f11d7aafa490f89ab3077ed12cd895fdb06a83e7))
* **sync:** persist late-acked unit bindings + stop appId-reuse wiping a freshly-synced shortcut ([#1052](https://github.com/danielcopper/decky-romm-sync/issues/1052), [#1036](https://github.com/danielcopper/decky-romm-sync/issues/1036)) ([#1109](https://github.com/danielcopper/decky-romm-sync/issues/1109)) ([2fdb145](https://github.com/danielcopper/decky-romm-sync/commit/2fdb14539c27ce3f74dd487ba2dc9809384894d7))
* **sync:** post-sync toast shows the true created/removed delta, not total_games ([#1112](https://github.com/danielcopper/decky-romm-sync/issues/1112)) ([3e018de](https://github.com/danielcopper/decky-romm-sync/commit/3e018de02d4a19a04d2ed69a4896c55852168b36)), closes [#744](https://github.com/danielcopper/decky-romm-sync/issues/744)
* **sync:** skip stale-collection cleanup on cancelled sync ([#1040](https://github.com/danielcopper/decky-romm-sync/issues/1040)) ([#1106](https://github.com/danielcopper/decky-romm-sync/issues/1106)) ([3a6c712](https://github.com/danielcopper/decky-romm-sync/commit/3a6c712b7bf9a1d7e1819829f7140f7a36ca852a))

## [0.22.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.21.0...decky-romm-sync-v0.22.0) (2026-06-19)


### Features

* **saves:** detect & gate save sync when savefiles_in_content_dir is on ([#239](https://github.com/danielcopper/decky-romm-sync/issues/239)) ([#963](https://github.com/danielcopper/decky-romm-sync/issues/963)) ([8ac2de2](https://github.com/danielcopper/decky-romm-sync/commit/8ac2de29a93da87e4aed5179a077e660c4b54dfe))


### Bug Fixes

* **connection:** bind stored token to its minting server origin ([#1015](https://github.com/danielcopper/decky-romm-sync/issues/1015), [#1038](https://github.com/danielcopper/decky-romm-sync/issues/1038), [#1039](https://github.com/danielcopper/decky-romm-sync/issues/1039)) ([#1089](https://github.com/danielcopper/decky-romm-sync/issues/1089)) ([a94e3d9](https://github.com/danielcopper/decky-romm-sync/commit/a94e3d93b80dfa0f8840cd2cb45fa65c6419d7a7))
* **migration:** fail loud when the migration_blocked gate is unwired ([#970](https://github.com/danielcopper/decky-romm-sync/issues/970)) ([#1093](https://github.com/danielcopper/decky-romm-sync/issues/1093)) ([aba54ab](https://github.com/danielcopper/decky-romm-sync/commit/aba54ab329f31cd6f0b2513e775bba40457ee663))
* **persistence:** BEGIN IMMEDIATE in the UoW to avoid un-retried SQLITE_BUSY_SNAPSHOT ([#1011](https://github.com/danielcopper/decky-romm-sync/issues/1011)) ([#1092](https://github.com/danielcopper/decky-romm-sync/issues/1092)) ([3674ef6](https://github.com/danielcopper/decky-romm-sync/commit/3674ef6f3b291252ae2b1ba5f3175b325b7ed3c6))
* **persistence:** crash-safe settings writes + corrupt-file quarantine ([#1010](https://github.com/danielcopper/decky-romm-sync/issues/1010)) ([#1090](https://github.com/danielcopper/decky-romm-sync/issues/1090)) ([d794705](https://github.com/danielcopper/decky-romm-sync/commit/d7947052d9fb5c4773e8ef742fe6b81ba3d9367d))
* **persistence:** surface settings-reset as a persistent acknowledgeable notice ([#1091](https://github.com/danielcopper/decky-romm-sync/issues/1091)) ([99eadb1](https://github.com/danielcopper/decky-romm-sync/commit/99eadb1957fb23b4918a172e813b156867b91b65))
* **saves:** adopt identical server save instead of POSTing a duplicate ([#1013](https://github.com/danielcopper/decky-romm-sync/issues/1013)) ([#1099](https://github.com/danielcopper/decky-romm-sync/issues/1099)) ([5e7dd62](https://github.com/danielcopper/decky-romm-sync/commit/5e7dd62cbb2b4a46e06cf76fc3dea835401c321a))
* **saves:** branch-6 conflicts on baseline divergence instead of silent download ([#1059](https://github.com/danielcopper/decky-romm-sync/issues/1059)) ([#1095](https://github.com/danielcopper/decky-romm-sync/issues/1095)) ([06652d1](https://github.com/danielcopper/decky-romm-sync/commit/06652d132c50d818b72f522ead0d244606ed99fc))
* **saves:** group the matrix local-file loop by canonical target ([#1006](https://github.com/danielcopper/decky-romm-sync/issues/1006)) ([#1096](https://github.com/danielcopper/decky-romm-sync/issues/1096)) ([d33ba7f](https://github.com/danielcopper/decky-romm-sync/commit/d33ba7f818553d9d97989eac0b733554dbc184a1))
* **saves:** hold the per-ROM sync lock across slot mutations ([#1057](https://github.com/danielcopper/decky-romm-sync/issues/1057)) ([#1100](https://github.com/danielcopper/decky-romm-sync/issues/1100)) ([d01a3fd](https://github.com/danielcopper/decky-romm-sync/commit/d01a3fd5f91bbb7df65a4acd482bece95a2e5a39))
* **saves:** legacy-slot wire contract — address slot:null saves + explicit confirm_slot_choice ([#1061](https://github.com/danielcopper/decky-romm-sync/issues/1061), [#1008](https://github.com/danielcopper/decky-romm-sync/issues/1008), [#1004](https://github.com/danielcopper/decky-romm-sync/issues/1004), [#1005](https://github.com/danielcopper/decky-romm-sync/issues/1005)) ([#1102](https://github.com/danielcopper/decky-romm-sync/issues/1102)) ([3e1864d](https://github.com/danielcopper/decky-romm-sync/commit/3e1864d3ae1dc0fd7ab577bc0f555be1ffd58c7c))
* **saves:** make switch_slot file handling coherent and backup-safe ([#1058](https://github.com/danielcopper/decky-romm-sync/issues/1058), [#965](https://github.com/danielcopper/decky-romm-sync/issues/965)) ([#1101](https://github.com/danielcopper/decky-romm-sync/issues/1101)) ([24d93a9](https://github.com/danielcopper/decky-romm-sync/commit/24d93a9a8f0bee1b0c3f44171843ebc410044153))
* **security:** reject path traversal in firmware/download joins via lib safe_join ([#1081](https://github.com/danielcopper/decky-romm-sync/issues/1081)) ([48e8839](https://github.com/danielcopper/decky-romm-sync/commit/48e883989d24f6859c532d42a1032fba335f9cae)), closes [#966](https://github.com/danielcopper/decky-romm-sync/issues/966) [#967](https://github.com/danielcopper/decky-romm-sync/issues/967) [#968](https://github.com/danielcopper/decky-romm-sync/issues/968)
* **shortcuts:** escape quotes in launch_options path to block argv injection ([#1084](https://github.com/danielcopper/decky-romm-sync/issues/1084)) ([16770f5](https://github.com/danielcopper/decky-romm-sync/commit/16770f551ded84c4fd94d824de76eafab4d4d45d)), closes [#969](https://github.com/danielcopper/decky-romm-sync/issues/969)
* **ui:** per-game BIOS panel ignores bios change-events for other platforms ([#1083](https://github.com/danielcopper/decky-romm-sync/issues/1083)) ([b44c6c7](https://github.com/danielcopper/decky-romm-sync/commit/b44c6c798a82c8a9deb34e85fdf0d148c208d353)), closes [#1082](https://github.com/danielcopper/decky-romm-sync/issues/1082)

## [0.21.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.20.0...decky-romm-sync-v0.21.0) (2026-06-08)


### ⚠ BREAKING CHANGES

* **downloads:** multi-file ROM downloads now extract into "<launch-file>/" (e.g. "Game.m3u/") instead of "<name>/". Multi-disc and single-disc bin/cue games installed before this version keep their old folder layout in ES-DE until re-downloaded; the plugin's own launch is unaffected. Lazy on-access healing for existing installs is tracked in #951.

### Features

* **cores:** per-game emulator/core override via RetroDECK -e + plugin DB ([#949](https://github.com/danielcopper/decky-romm-sync/issues/949)) ([968df1d](https://github.com/danielcopper/decky-romm-sync/commit/968df1df44e36d7c9a4ce0fda42e84a8ca805671))
* **cores:** plugin owns emulator selection — per-platform core in settings.json, always -e, drop gamelist ([#953](https://github.com/danielcopper/decky-romm-sync/issues/953)) ([384ec5e](https://github.com/danielcopper/decky-romm-sync/commit/384ec5eaf4241c2d19cad4d224a131b88c0fb6eb))
* **downloads:** name multi-file ROM folders after a game playlist so ES-DE collapses them ([#952](https://github.com/danielcopper/decky-romm-sync/issues/952)) ([d55ed09](https://github.com/danielcopper/decky-romm-sync/commit/d55ed0945d1c63f37e37d762a2db115265469068))
* **ui:** add per-platform BIOS delete to the System page ([#934](https://github.com/danielcopper/decky-romm-sync/issues/934)) ([73f2983](https://github.com/danielcopper/decky-romm-sync/commit/73f29835e41c3e51955dfbfedd7adb4eefb7e641))
* **ui:** highlight the active core in the game-page BIOS list ([#955](https://github.com/danielcopper/decky-romm-sync/issues/955)) ([#959](https://github.com/danielcopper/decky-romm-sync/issues/959)) ([fad88b1](https://github.com/danielcopper/decky-romm-sync/commit/fad88b17a4e083fc935794e824cfd0f41b541aa6))
* **ui:** per-game core menu — (system) marker + 'Use System Override' reset item ([#958](https://github.com/danielcopper/decky-romm-sync/issues/958)) ([973672e](https://github.com/danielcopper/decky-romm-sync/commit/973672e6ac74a3de5d49f9ac9f522aea3cbfbd3f))


### Bug Fixes

* **auth:** drop empty Bearer header that deadlocks fresh setup ([#950](https://github.com/danielcopper/decky-romm-sync/issues/950)) ([27f6bae](https://github.com/danielcopper/decky-romm-sync/commit/27f6bae99e82a9de0ec9d952b6cd13590eaa81db)), closes [#928](https://github.com/danielcopper/decky-romm-sync/issues/928)
* **cores:** normalize RomM slug → RetroDECK system before core/gamelist seams ([#919](https://github.com/danielcopper/decky-romm-sync/issues/919)) ([0e27f34](https://github.com/danielcopper/decky-romm-sync/commit/0e27f34fe377cf70d738bceeaaa9bd89eaf2e4d6)), closes [#906](https://github.com/danielcopper/decky-romm-sync/issues/906)
* **cores:** surface active-core fields on no-BIOS platforms so the per-game core menu renders ([#927](https://github.com/danielcopper/decky-romm-sync/issues/927)) ([9da0926](https://github.com/danielcopper/decky-romm-sync/commit/9da0926f31c1f3055231f8e8908dc472cdbc58ab))
* **firmware:** read asdict bios files by key so per-platform BIOS delete works ([#931](https://github.com/danielcopper/decky-romm-sync/issues/931)) ([691c0e7](https://github.com/danielcopper/decky-romm-sync/commit/691c0e76ee3400f29c7b195d2f106e03fefbae15))
* **library:** heartbeat the shortcut scan and scan once per run ([#946](https://github.com/danielcopper/decky-romm-sync/issues/946)) ([8010224](https://github.com/danielcopper/decky-romm-sync/commit/801022486a033bdc41dd3dab94674052f3574daa)), closes [#930](https://github.com/danielcopper/decky-romm-sync/issues/930)
* **paths:** surface RetroDECK config health instead of silent stale-root fallback ([#957](https://github.com/danielcopper/decky-romm-sync/issues/957)) ([51c07a1](https://github.com/danielcopper/decky-romm-sync/commit/51c07a1aeb9e82ee989a97b71373146372dee645))
* **ui:** show the per-game core-switch warning only when the filename triggers it ([#932](https://github.com/danielcopper/decky-romm-sync/issues/932)) ([ba16d46](https://github.com/danielcopper/decky-romm-sync/commit/ba16d463d8ba958a0548ad680e4e687e40eb424d))
* **ui:** single save-compatibility banner + emit bios event on BIOS delete ([#940](https://github.com/danielcopper/decky-romm-sync/issues/940)) ([69e2b1d](https://github.com/danielcopper/decky-romm-sync/commit/69e2b1d2ecacab01ac83c47205deaecad70b9096))
* **ui:** System page lists only currently-synced systems ([#956](https://github.com/danielcopper/decky-romm-sync/issues/956)) ([#960](https://github.com/danielcopper/decky-romm-sync/issues/960)) ([8f3ec42](https://github.com/danielcopper/decky-romm-sync/commit/8f3ec42f0f72835bf56a6cd165bba7b9a0e538ad))
* **ui:** thread rom_filename so the game-detail reads the per-game active core ([#937](https://github.com/danielcopper/decky-romm-sync/issues/937)) ([09de015](https://github.com/danielcopper/decky-romm-sync/commit/09de01586dbda5f443c835bd15cd23b79aa1ccfe))

## [0.20.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.19.0...decky-romm-sync-v0.20.0) (2026-06-05)


### ⚠ BREAKING CHANGES

The JSON→SQLite migration and the rebuilt ROM launcher both require a re-sync
after updating, and old Steam shortcuts must be removed. **Please read before
upgrading.**

**Your data is safe:** downloaded ROM files and on-disk save files are untouched,
and nothing on the RomM server changes. Only the plugin's local tracking state
resets and the Steam shortcuts are recreated (the launcher's path changed, so
every shortcut gets a new app ID).

**Upgrade steps — in order:**

1. **If you use save sync:** in the QAM, open **Settings** and press **Sync All
   Saves Now**, so your latest saves are on RomM before the local state resets.
2. In the QAM, open **Data Management** and press **Remove All RomM Shortcuts** —
   do this on the *current* version, before upgrading, so the old shortcuts are
   cleaned up properly.
3. Upgrade the plugin, then open **Settings** and confirm your configuration is
   correct.
4. Re-sync your library from RomM. This recreates the shortcuts and rebuilds the
   plugin's tracking state; save-sync baselines re-establish on this sync.

**Playtime** is restored automatically — opening a game's detail page pulls its
total back from RomM (per game, on first view). Not restored: per-game session
counts and "last played" timestamps, and any playtime that was never synced to
RomM.

The old JSON files (`state.json`, `metadata_cache.json`, `firmware_cache.json`,
`save_sync_state.json`) are silently ignored and can be deleted by hand from the
plugin's data directory.

### Features

* **auth:** add RomM Client API Token authentication ([#849](https://github.com/danielcopper/decky-romm-sync/issues/849)) ([67a2e96](https://github.com/danielcopper/decky-romm-sync/commit/67a2e96fdcc1179533694452096be35cad83d122)), closes [#163](https://github.com/danielcopper/decky-romm-sync/issues/163)
* **domain:** add mid-tier aggregates for [#788](https://github.com/danielcopper/decky-romm-sync/issues/788) ([#816](https://github.com/danielcopper/decky-romm-sync/issues/816)) ([8f9e2bc](https://github.com/danielcopper/decky-romm-sync/commit/8f9e2bc4af13dc18e6b3adc99b441855566b3803))
* **domain:** add RomSaveState and SyncRun aggregates for [#788](https://github.com/danielcopper/decky-romm-sync/issues/788) ([#817](https://github.com/danielcopper/decky-romm-sync/issues/817)) ([3b563ce](https://github.com/danielcopper/decky-romm-sync/commit/3b563ce6e3b999a648b82e6a6d33a96470b1c5f7))
* **domain:** aggregate enforcement infrastructure for [#788](https://github.com/danielcopper/decky-romm-sync/issues/788) ([#814](https://github.com/danielcopper/decky-romm-sync/issues/814)) ([53a4868](https://github.com/danielcopper/decky-romm-sync/commit/53a4868184a5240ff611d930b90a65c483e90fe6))
* **domain:** simple aggregates (Device, SyncSettings, Playtime) for [#788](https://github.com/danielcopper/decky-romm-sync/issues/788) ([#815](https://github.com/danielcopper/decky-romm-sync/issues/815)) ([cbc4fc0](https://github.com/danielcopper/decky-romm-sync/commit/cbc4fc0052b95063d732376a7b1c6cda6e90271c))
* **persistence:** add SQLite migration framework (user_version) for [#781](https://github.com/danielcopper/decky-romm-sync/issues/781) ([#819](https://github.com/danielcopper/decky-romm-sync/issues/819)) ([84b5f3d](https://github.com/danielcopper/decky-romm-sync/commit/84b5f3dd28e3e51de742e9eb929223f3fa103dbc))
* **persistence:** add SQLite repository adapters + sync Unit of Work ([#826](https://github.com/danielcopper/decky-romm-sync/issues/826)) ([a8334e2](https://github.com/danielcopper/decky-romm-sync/commit/a8334e2760bc9ab32b8427156b8427accc023d84)), closes [#783](https://github.com/danielcopper/decky-romm-sync/issues/783)
* **persistence:** define Repository Protocols ([#782](https://github.com/danielcopper/decky-romm-sync/issues/782)) ([#825](https://github.com/danielcopper/decky-romm-sync/issues/825)) ([3955af6](https://github.com/danielcopper/decky-romm-sync/commit/3955af6ce2a6da27a1c0db2a0bf94bd01ea72b92))
* **persistence:** SQLite schema DDL + table layout for [#780](https://github.com/danielcopper/decky-romm-sync/issues/780) ([#818](https://github.com/danielcopper/decky-romm-sync/issues/818)) ([a9fea00](https://github.com/danielcopper/decky-romm-sync/commit/a9fea008c802cac5553c5c310d935177cc754a2b))
* **playtime:** reconcile playtime from RomM notes on game-detail open ([#905](https://github.com/danielcopper/decky-romm-sync/issues/905)) ([2e25eaf](https://github.com/danielcopper/decky-romm-sync/commit/2e25eaf08502c87d6aa8688364c31dc89aef7afa))
* **saves:** single-token memory-card extensions, keyed by RetroDECK system ([#904](https://github.com/danielcopper/decky-romm-sync/issues/904)) ([040defd](https://github.com/danielcopper/decky-romm-sync/commit/040defd6a932a3ccfd259675562c43dcf62a6820))


### Bug Fixes

* **ci:** skip docs-check on release-please file changes ([#800](https://github.com/danielcopper/decky-romm-sync/issues/800)) ([451217d](https://github.com/danielcopper/decky-romm-sync/commit/451217d2dafd763a57925de9da080abcff7e74b9))
* **docs:** exclude adr/ from published MkDocs site ([#809](https://github.com/danielcopper/decky-romm-sync/issues/809)) ([ad5c510](https://github.com/danielcopper/decky-romm-sync/commit/ad5c5105fc8ac2b838e3c814d236557d010af93e))
* **downloads:** key multi-file detection on total file count, not has_multiple_files ([#857](https://github.com/danielcopper/decky-romm-sync/issues/857)) ([c49aac6](https://github.com/danielcopper/decky-romm-sync/commit/c49aac68fb4b605a05247560223d6a302bfbf1fe)), closes [#855](https://github.com/danielcopper/decky-romm-sync/issues/855) [#837](https://github.com/danielcopper/decky-romm-sync/issues/837)
* **persistence:** upsert roms registry so re-sync keeps per-ROM children ([#888](https://github.com/danielcopper/decky-romm-sync/issues/888)) ([5b65fde](https://github.com/danielcopper/decky-romm-sync/commit/5b65fde7947e01598e14db2f6a3b359d43d6b16b)), closes [#887](https://github.com/danielcopper/decky-romm-sync/issues/887)
* **saves:** allow null tracked_save_id for hash-only baselines ([#873](https://github.com/danielcopper/decky-romm-sync/issues/873)) ([7de822a](https://github.com/danielcopper/decky-romm-sync/commit/7de822af6fcb5bef64ebbcabdf8159d2a6e01f4d))
* **saves:** register device with /etc/machine-id fingerprint ([#880](https://github.com/danielcopper/decky-romm-sync/issues/880)) ([494f73b](https://github.com/danielcopper/decky-romm-sync/commit/494f73be9ae274b5786f534b29e17ded738c5442))
* **saves:** serialize StatusService save-status RMW under rom_lock ([#874](https://github.com/danielcopper/decky-romm-sync/issues/874)) ([86d4fc7](https://github.com/danielcopper/decky-romm-sync/commit/86d4fc7e349737e4ed747e0d4930ff8afe0efe71))
* **types:** make @decky/ui + callable boundary types honest ([#858](https://github.com/danielcopper/decky-romm-sync/issues/858)) ([9f1e270](https://github.com/danielcopper/decky-romm-sync/commit/9f1e270561188e4d5a1951a5898985b5ceb59093))


### Miscellaneous Chores

* **persistence:** flag JSON→SQLite cutover as a breaking upgrade ([#913](https://github.com/danielcopper/decky-romm-sync/issues/913)) ([07e0665](https://github.com/danielcopper/decky-romm-sync/commit/07e06659f9ca5c95491591bb7ba9c6a8a6dc99ba))

## [0.19.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.18.0...decky-romm-sync-v0.19.0) (2026-05-24)


### Features

* **artwork:** resolve SGDB game via cascade with manual picker ([#762](https://github.com/danielcopper/decky-romm-sync/issues/762)) ([fc53363](https://github.com/danielcopper/decky-romm-sync/commit/fc53363fea4e6ac6ec3e01044f9127eb69e5d476))
* **library:** sync RomM smart collections ([#796](https://github.com/danielcopper/decky-romm-sync/issues/796)) ([c65b4ab](https://github.com/danielcopper/decky-romm-sync/commit/c65b4ab22ef309293077904822e866998c55087c))


### Bug Fixes

* **saves:** show focus outline on slot wizard buttons ([#768](https://github.com/danielcopper/decky-romm-sync/issues/768)) ([c3aedb6](https://github.com/danielcopper/decky-romm-sync/commit/c3aedb6930d04c98b8c2981929d151c5a8952fc1)), closes [#757](https://github.com/danielcopper/decky-romm-sync/issues/757)
* **ui:** skip non-scrollable ancestors in scroll-parent lookup ([#770](https://github.com/danielcopper/decky-romm-sync/issues/770)) ([06b694b](https://github.com/danielcopper/decky-romm-sync/commit/06b694b41baea7b06a8ed07a8c98800cb56a657c)), closes [#767](https://github.com/danielcopper/decky-romm-sync/issues/767)

## [0.18.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.17.1...decky-romm-sync-v0.18.0) (2026-05-21)


### Features

* **bootstrap:** add PluginMetadataReader Protocol + adapter ([#576](https://github.com/danielcopper/decky-romm-sync/issues/576)b) ([#606](https://github.com/danielcopper/decky-romm-sync/issues/606)) ([69d739d](https://github.com/danielcopper/decky-romm-sync/commit/69d739d72a924510438a5964a1f0d9be34250bd7))
* **bootstrap:** thread PluginMetadataReader through CallbackBundle ([#699](https://github.com/danielcopper/decky-romm-sync/issues/699)) ([085997f](https://github.com/danielcopper/decky-romm-sync/commit/085997fceb9c98f9ca0a248a2ef2e9e47423b0e5))
* **downloads:** emit download_failed event on download failure ([#632](https://github.com/danielcopper/decky-romm-sync/issues/632)) ([#651](https://github.com/danielcopper/decky-romm-sync/issues/651)) ([59526af](https://github.com/danielcopper/decky-romm-sync/commit/59526affc3e5c68f68999233881001acf1f636ae))
* **launch:** collapse 3 sequential callables into evaluate_launch ([#458](https://github.com/danielcopper/decky-romm-sync/issues/458)) ([#463](https://github.com/danielcopper/decky-romm-sync/issues/463)) ([6ddac44](https://github.com/danielcopper/decky-romm-sync/commit/6ddac443dfc970f58e46b775ce83a919e1954953))
* **lib:** introduce ListResult typed-subtype union ([#623](https://github.com/danielcopper/decky-romm-sync/issues/623)) ([#636](https://github.com/danielcopper/decky-romm-sync/issues/636)) ([189f956](https://github.com/danielcopper/decky-romm-sync/commit/189f95654b62007747bd36afcc8b6f9d3765e6cc))
* **library:** per-unit sync pipeline — incremental shortcut delivery ([#433](https://github.com/danielcopper/decky-romm-sync/issues/433)) ([5675d66](https://github.com/danielcopper/decky-romm-sync/commit/5675d66fe2420bbfc65a4cf0c491a329524e67d0))
* **lint:** add ESLint with React + a11y + hooks plugins ([#608](https://github.com/danielcopper/decky-romm-sync/issues/608)) ([#618](https://github.com/danielcopper/decky-romm-sync/issues/618)) ([628cc72](https://github.com/danielcopper/decky-romm-sync/commit/628cc7230d5c8ac7cb724113f6efdf2af4534839))
* **saves+ui:** ship pre-computed display fields on getSaveStatus/getBiosStatus ([#456](https://github.com/danielcopper/decky-romm-sync/issues/456)) ([#460](https://github.com/danielcopper/decky-romm-sync/issues/460)) ([cfa019e](https://github.com/danielcopper/decky-romm-sync/commit/cfa019ee95993f0c654293ca5868dbf588f37894))
* **saves:** add recommended_action to SaveSetupInfo; collapse SlotSetupWizard auto-confirm ([#457](https://github.com/danielcopper/decky-romm-sync/issues/457)) ([#462](https://github.com/danielcopper/decky-romm-sync/issues/462)) ([bb8c227](https://github.com/danielcopper/decky-romm-sync/commit/bb8c2278603c65176bc6132d778f628240310325))
* **scripts:** ban filesystem-touch patterns in services/ ([#673](https://github.com/danielcopper/decky-romm-sync/issues/673)) ([#676](https://github.com/danielcopper/decky-romm-sync/issues/676)) ([f65db18](https://github.com/danielcopper/decky-romm-sync/commit/f65db18e2df00948e1b053ed793bbbae1fb8ac0e))
* **session:** collapse handleGameStop into finalize_game_session ([#459](https://github.com/danielcopper/decky-romm-sync/issues/459)) ([#464](https://github.com/danielcopper/decky-romm-sync/issues/464)) ([27e8e19](https://github.com/danielcopper/decky-romm-sync/commit/27e8e195da59f0ccea2ee851ba7ddace8e3aff31))
* **test:** add @decky/api event-listener mock harness for component tests ([#701](https://github.com/danielcopper/decky-romm-sync/issues/701)) ([091ccc9](https://github.com/danielcopper/decky-romm-sync/commit/091ccc9990d909ce88c908414dc1be64355c9baa))
* **test:** bootstrap Vitest + RTL + Sonar lcov ingestion ([#616](https://github.com/danielcopper/decky-romm-sync/issues/616)) ([#633](https://github.com/danielcopper/decky-romm-sync/issues/633)) ([be18bcc](https://github.com/danielcopper/decky-romm-sync/commit/be18bcc60eab8d3839ec027d61bb7fd1fe19612a))
* **test:** introduce FakeRommApi fixture ([#662](https://github.com/danielcopper/decky-romm-sync/issues/662)) ([#665](https://github.com/danielcopper/decky-romm-sync/issues/665)) ([a1f629e](https://github.com/danielcopper/decky-romm-sync/commit/a1f629ee5b9336f0cb1a372014d3c14cd898f071))


### Bug Fixes

* **adapters:** set User-Agent on RomM + SteamGridDB requests ([#720](https://github.com/danielcopper/decky-romm-sync/issues/720)) ([2a71736](https://github.com/danielcopper/decky-romm-sync/commit/2a717367913054ab4a1f93c8429f035df2e386af)), closes [#249](https://github.com/danielcopper/decky-romm-sync/issues/249) [#719](https://github.com/danielcopper/decky-romm-sync/issues/719)
* **firmware:** use wall-clock for cache TTL ([#344](https://github.com/danielcopper/decky-romm-sync/issues/344)) ([#406](https://github.com/danielcopper/decky-romm-sync/issues/406)) ([f650e7c](https://github.com/danielcopper/decky-romm-sync/commit/f650e7c35a434113920c57b9140144c8a4369823))
* **launch_gate:** prevent silent abort→proceed inversion in ensureTrackingConfigured ([#656](https://github.com/danielcopper/decky-romm-sync/issues/656)) ([d64ee99](https://github.com/danielcopper/decky-romm-sync/commit/d64ee996d2853d1906a7e3a05e02b183a0f0538a))
* **launch_gate:** warn-not-allow when save-status check fails ([#629](https://github.com/danielcopper/decky-romm-sync/issues/629)) ([#638](https://github.com/danielcopper/decky-romm-sync/issues/638)) ([8f5e038](https://github.com/danielcopper/decky-romm-sync/commit/8f5e0382a234d60a61832e59356bda6fee925974))
* **library:** clear pending_prefetched_units on start_sync ([#555](https://github.com/danielcopper/decky-romm-sync/issues/555)) ([#580](https://github.com/danielcopper/decky-romm-sync/issues/580)) ([b603efe](https://github.com/danielcopper/decky-romm-sync/commit/b603efe0b96152934561a21fc3be4b393ecba95f))
* **library:** handle pagination failure without wiping shortcuts ([#630](https://github.com/danielcopper/decky-romm-sync/issues/630)) ([#641](https://github.com/danielcopper/decky-romm-sync/issues/641)) ([1610168](https://github.com/danielcopper/decky-romm-sync/commit/1610168c34f2bc0cb6ad8f695943b979ff75e81a))
* **library:** hoist refreshBios to function declaration ([#655](https://github.com/danielcopper/decky-romm-sync/issues/655)) ([b648670](https://github.com/danielcopper/decky-romm-sync/commit/b6486707b06d4501513de17792a588e52df7afb0))
* **library:** short-circuit apply for incremental-skip units ([#741](https://github.com/danielcopper/decky-romm-sync/issues/741)) ([38404bc](https://github.com/danielcopper/decky-romm-sync/commit/38404bca278d13c290b8981a610d4793efa51687))
* **library:** stop registry writes from clobbering peer-owned fields ([#746](https://github.com/danielcopper/decky-romm-sync/issues/746)) ([3ab1941](https://github.com/danielcopper/decky-romm-sync/commit/3ab194172fe11d6a08a37de565e702a1820e56b2))
* **library:** thread reporter + plugin_dir through configs ([#576](https://github.com/danielcopper/decky-romm-sync/issues/576)a) ([#605](https://github.com/danielcopper/decky-romm-sync/issues/605)) ([faa2416](https://github.com/danielcopper/decky-romm-sync/commit/faa2416cc14e5c5af77e5a6b324628051727c5f3))
* **main:** surface handleCancel status messages to the user ([#734](https://github.com/danielcopper/decky-romm-sync/issues/734)) ([8788797](https://github.com/danielcopper/decky-romm-sync/commit/87887970054db986f18de71895f9bd6f6451ffdc))
* **migration:** wire MigrationService task shutdown into plugin unload ([#731](https://github.com/danielcopper/decky-romm-sync/issues/731)) ([fe628fc](https://github.com/danielcopper/decky-romm-sync/commit/fe628fcf48b4277f1d7e6a7993c8e8fd24c8c8c5)), closes [#726](https://github.com/danielcopper/decky-romm-sync/issues/726)
* **python:** align dev/CI Python to Decky's embedded 3.11 ([#435](https://github.com/danielcopper/decky-romm-sync/issues/435)) ([76eb65b](https://github.com/danielcopper/decky-romm-sync/commit/76eb65b1ad0e791eb11c46bfd75b1de45745384d))
* **rom_removal:** include errors in uninstall_all_roms response ([#631](https://github.com/danielcopper/decky-romm-sync/issues/631)) ([#645](https://github.com/danielcopper/decky-romm-sync/issues/645)) ([06a41c8](https://github.com/danielcopper/decky-romm-sync/commit/06a41c83574c84e74bfd1ba5f3187bda1938da77))
* **saves:** block destructive delete-slot confirm when fetch failed ([#626](https://github.com/danielcopper/decky-romm-sync/issues/626)) ([#646](https://github.com/danielcopper/decky-romm-sync/issues/646)) ([b226784](https://github.com/danielcopper/decky-romm-sync/commit/b22678480c0bed9e264cbcd1c0091f820f061d63))
* **saves:** distinct server-unreachable status for rollback_to_version + list_file_versions ([#627](https://github.com/danielcopper/decky-romm-sync/issues/627)) ([#648](https://github.com/danielcopper/decky-romm-sync/issues/648)) ([e664ea5](https://github.com/danielcopper/decky-romm-sync/commit/e664ea5115dbffe00776b4e132407d4726f7c141))
* **saves:** inject HostnameProvider in SyncEngine ([CP] no-I/O) ([#515](https://github.com/danielcopper/decky-romm-sync/issues/515)) ([82a39eb](https://github.com/danielcopper/decky-romm-sync/commit/82a39eb2c19367be23550b6249edee43bde31507)), closes [#491](https://github.com/danielcopper/decky-romm-sync/issues/491)
* **saves:** persist file sync state on every upload path ([#409](https://github.com/danielcopper/decky-romm-sync/issues/409)) ([#445](https://github.com/danielcopper/decky-romm-sync/issues/445)) ([2977207](https://github.com/danielcopper/decky-romm-sync/commit/2977207b959c496bdfd2b1ebc2ce850bb799b70a))
* **saves:** persist slot promotion in PUT-path upload ([#346](https://github.com/danielcopper/decky-romm-sync/issues/346)) ([#408](https://github.com/danielcopper/decky-romm-sync/issues/408)) ([4aa7cd9](https://github.com/danielcopper/decky-romm-sync/commit/4aa7cd95d7fa858759b96761ec091e2146094a9a))
* **saves:** preserve slot config on delete + confirm before platform delete ([#281](https://github.com/danielcopper/decky-romm-sync/issues/281)) ([944b447](https://github.com/danielcopper/decky-romm-sync/commit/944b447d8fc15f92f95b51dbcf09ed65078088f9))
* **saves:** preserve slot map on list-saves API failure ([#625](https://github.com/danielcopper/decky-romm-sync/issues/625)) ([#644](https://github.com/danielcopper/decky-romm-sync/issues/644)) ([49b0625](https://github.com/danielcopper/decky-romm-sync/commit/49b0625196b8573588b60a65a08d2d05a320bafe))
* **saves:** record PUT uploads in own_upload_ids for correct attribution ([#749](https://github.com/danielcopper/decky-romm-sync/issues/749)) ([9dd96f9](https://github.com/danielcopper/decky-romm-sync/commit/9dd96f96efe7610d66532ad91b4e380d1c784a14)), closes [#276](https://github.com/danielcopper/decky-romm-sync/issues/276)
* **saves:** round-trip server_save_id through resolve_sync_conflict to close TOCTOU ([#384](https://github.com/danielcopper/decky-romm-sync/issues/384)) ([#446](https://github.com/danielcopper/decky-romm-sync/issues/446)) ([0e57d79](https://github.com/danielcopper/decky-romm-sync/commit/0e57d790631cee38bd6a1e376072289bc7da68b3))
* **saves:** sanitize server-supplied and frontend filenames ([#224](https://github.com/danielcopper/decky-romm-sync/issues/224)) ([#283](https://github.com/danielcopper/decky-romm-sync/issues/283)) ([a309b9d](https://github.com/danielcopper/decky-romm-sync/commit/a309b9d43228ce6460da3b801a708475994d6485))
* **saves:** split 'not_found' rollback status into ROM-not-installed vs version-deleted ([#653](https://github.com/danielcopper/decky-romm-sync/issues/653)) ([#674](https://github.com/danielcopper/decky-romm-sync/issues/674)) ([eba1532](https://github.com/danielcopper/decky-romm-sync/commit/eba1532fe1824c5fa4df7b8ca3843612cb7f61d1))
* **saves:** surface server-query-failed flag in get_save_status ([#628](https://github.com/danielcopper/decky-romm-sync/issues/628)) ([#649](https://github.com/danielcopper/decky-romm-sync/issues/649)) ([939ee53](https://github.com/danielcopper/decky-romm-sync/commit/939ee531af8d8af0297b2fc3e51f84ab0b8f25f5))
* **saves:** use server-canonical filename for both conflict-resolution paths ([#385](https://github.com/danielcopper/decky-romm-sync/issues/385)) ([#444](https://github.com/danielcopper/decky-romm-sync/issues/444)) ([4a4c893](https://github.com/danielcopper/decky-romm-sync/commit/4a4c893905fe2669e972d1e3a734210e82d77385))
* **saves:** wizard distinguishes server-unreachable from no-server-saves ([#624](https://github.com/danielcopper/decky-romm-sync/issues/624)) ([#650](https://github.com/danielcopper/decky-romm-sync/issues/650)) ([edee2a3](https://github.com/danielcopper/decky-romm-sync/commit/edee2a3a55389dc364e8638f1d7144daa446cef0))
* **session:** remove dead totalPausedMs writes ([#635](https://github.com/danielcopper/decky-romm-sync/issues/635)) ([9c3829c](https://github.com/danielcopper/decky-romm-sync/commit/9c3829c76e56fa1261f621a0dfca7d3c1b654b70)), closes [#634](https://github.com/danielcopper/decky-romm-sync/issues/634)
* **session:** wire SessionLifecycleService task shutdown into plugin unload ([#732](https://github.com/danielcopper/decky-romm-sync/issues/732)) ([aeaca4a](https://github.com/danielcopper/decky-romm-sync/commit/aeaca4a7b5d4be78083e823a6130378da10d74b2)), closes [#727](https://github.com/danielcopper/decky-romm-sync/issues/727)
* **sync:** reject sync_preview snapshots older than 30 minutes ([#345](https://github.com/danielcopper/decky-romm-sync/issues/345)) ([#407](https://github.com/danielcopper/decky-romm-sync/issues/407)) ([e924fa7](https://github.com/danielcopper/decky-romm-sync/commit/e924fa75cca190e9cb07bf138388baa767241dab))
* **tests:** unbreak migration save-sort error-injection tests ([#516](https://github.com/danielcopper/decky-romm-sync/issues/516)) ([12b6603](https://github.com/danielcopper/decky-romm-sync/commit/12b6603181d4b5bbc35cf26aabd135730e5b9234)), closes [#493](https://github.com/danielcopper/decky-romm-sync/issues/493)
* **ui:** make backend authoritative for sync progress, fix indicator + button state ([#754](https://github.com/danielcopper/decky-romm-sync/issues/754)) ([3fcbac4](https://github.com/danielcopper/decky-romm-sync/commit/3fcbac4938c42572078ae266f85b3416ef00bb44))
* **ui:** re-read cancelled closure in refreshBiosInBackground ([#730](https://github.com/danielcopper/decky-romm-sync/issues/730)) ([202cc12](https://github.com/danielcopper/decky-romm-sync/commit/202cc12954db749c4739d38bc07086c81ecb43e0))

## [0.17.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.17.0...decky-romm-sync-v0.17.1) (2026-05-07)


### Bug Fixes

* **game-detail:** scroll to top on focus of action buttons ([#162](https://github.com/danielcopper/decky-romm-sync/issues/162)) ([#270](https://github.com/danielcopper/decky-romm-sync/issues/270)) ([6bd28c1](https://github.com/danielcopper/decky-romm-sync/commit/6bd28c1e4d00d980804ed2ef2b46ad8a7566402b))
* **qam:** scroll and focus to top on QAM page navigation ([#161](https://github.com/danielcopper/decky-romm-sync/issues/161)) ([#266](https://github.com/danielcopper/decky-romm-sync/issues/266)) ([4ddd473](https://github.com/danielcopper/decky-romm-sync/commit/4ddd473f7ca4ad282e72788ffb0d5425a841ff31))

## [0.17.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.16.0...decky-romm-sync-v0.17.0) (2026-05-04)


### ⚠ BREAKING CHANGES

* **downloads:** Existing installs of nested single-file ROMs were stored locally without their file extension. Affected ROMs must be re-downloaded (or re-synced via the plugin) after updating so the on-disk filename is corrected — buggy entries cannot be patched in place.

### Bug Fixes

* **downloads:** preserve file extension for nested single-file ROMs ([#226](https://github.com/danielcopper/decky-romm-sync/issues/226)) ([#263](https://github.com/danielcopper/decky-romm-sync/issues/263)) ([dbe14f4](https://github.com/danielcopper/decky-romm-sync/commit/dbe14f47f1c586db3d2f6ba781f0ae6bc54e7388))
* **migration:** block all ops during pending RetroDECK path migration ([#261](https://github.com/danielcopper/decky-romm-sync/issues/261)) ([afd5939](https://github.com/danielcopper/decky-romm-sync/commit/afd59393be88e4f1c032448a08475668e8ffc18f))

## [0.16.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.15.0...decky-romm-sync-v0.16.0) (2026-05-03)


### ⚠ BREAKING CHANGES

* **api:** This plugin now requires RomM server 4.8.1 or newer. Servers running 4.7.x or 4.8.0 are hard-rejected with a full error page and the plugin is inert. You MUST update your RomM server to exactly 4.8.1 or newer before installing this release — there is no graceful fallback.

### Features

* **saves:** auto-detect migration state across plugin lifecycle ([#240](https://github.com/danielcopper/decky-romm-sync/issues/240)) ([94c7e78](https://github.com/danielcopper/decky-romm-sync/commit/94c7e78c6f8c58babfb2967ed963cc42b1f4b720))
* **saves:** device list + client_version reconciliation ([#247](https://github.com/danielcopper/decky-romm-sync/issues/247)) ([2428f66](https://github.com/danielcopper/decky-romm-sync/commit/2428f661d18f3c1ff9a9cddd3e9a6e4b995229d1))
* **saves:** redesign saves tab with slot-based collapsible layout ([#220](https://github.com/danielcopper/decky-romm-sync/issues/220)) ([ebb4d56](https://github.com/danielcopper/decky-romm-sync/commit/ebb4d567df7e8c73a6359651996c624b321d4487))
* **saves:** save version history and rollback UI ([#225](https://github.com/danielcopper/decky-romm-sync/issues/225)) ([4bc8ff1](https://github.com/danielcopper/decky-romm-sync/commit/4bc8ff1a03347565e08116fecc9931b8a543d19b))
* **saves:** show offline indicators in play section and saves tab ([#221](https://github.com/danielcopper/decky-romm-sync/issues/221)) ([#223](https://github.com/danielcopper/decky-romm-sync/issues/223)) ([78331c0](https://github.com/danielcopper/decky-romm-sync/commit/78331c0badf19156c33d31ab6910caa1c369efa3))
* **saves:** show success toast on migration completion ([#234](https://github.com/danielcopper/decky-romm-sync/issues/234)) ([82f7af8](https://github.com/danielcopper/decky-romm-sync/commit/82f7af8bfd08a1e577e4b934826adb2a9782d3b1))
* **saves:** slot deletion with server capabilities system ([#245](https://github.com/danielcopper/decky-romm-sync/issues/245)) ([b59e231](https://github.com/danielcopper/decky-romm-sync/commit/b59e231d432c9300c9f20dba9a6f048199180ecd))


### Bug Fixes

* **saves:** close post-exit sync race during pending save-sort migration ([#241](https://github.com/danielcopper/decky-romm-sync/issues/241)) ([4a204bb](https://github.com/danielcopper/decky-romm-sync/commit/4a204bbf88de900cc0c7fd1d4dacdd1ad412de33))
* **saves:** resolve corename from retroarch .info, split retrodeck config adapter ([#227](https://github.com/danielcopper/decky-romm-sync/issues/227)) ([2f27f8e](https://github.com/danielcopper/decky-romm-sync/commit/2f27f8e563fc0fede0a39f0ac981df2821157c50))
* **saves:** resolve corename via retroarch .info for sort-by-core save paths ([#233](https://github.com/danielcopper/decky-romm-sync/issues/233)) ([089e455](https://github.com/danielcopper/decky-romm-sync/commit/089e4559e65de4fa158e15340270c8feb96c76ef))


### Miscellaneous Chores

* **api:** require RomM 4.8.1, drop v4.6 support, polish version error UI ([#246](https://github.com/danielcopper/decky-romm-sync/issues/246)) ([7f616f7](https://github.com/danielcopper/decky-romm-sync/commit/7f616f7034a0b3149783d0b1182bc6dec6504d52))

## [0.15.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.14.0...decky-romm-sync-v0.15.0) (2026-04-01)


### Features

* **adapters:** SaveApiV47 device sync methods ([#182](https://github.com/danielcopper/decky-romm-sync/issues/182)) ([#187](https://github.com/danielcopper/decky-romm-sync/issues/187)) ([ef1340e](https://github.com/danielcopper/decky-romm-sync/commit/ef1340eb987d34301152cee207f382632e0b0634))
* **domain:** save sync v2 domain logic ([#183](https://github.com/danielcopper/decky-romm-sync/issues/183)) ([#189](https://github.com/danielcopper/decky-romm-sync/issues/189)) ([b3bab71](https://github.com/danielcopper/decky-romm-sync/commit/b3bab71a60df28bb6492d9b3858b8e01cb411bab))
* Save Sync v2 Frontend — device info, slots, device sync status ([#185](https://github.com/danielcopper/decky-romm-sync/issues/185)) ([#191](https://github.com/danielcopper/decky-romm-sync/issues/191)) ([2ce96be](https://github.com/danielcopper/decky-romm-sync/commit/2ce96bed44ca379a1a11da4580cfed487970a8d1))
* **saves:** expand save file extensions for DS and Sega CD ([#196](https://github.com/danielcopper/decky-romm-sync/issues/196)) ([#204](https://github.com/danielcopper/decky-romm-sync/issues/204)) ([e57b51b](https://github.com/danielcopper/decky-romm-sync/commit/e57b51bb1783ffecff42a680f744d9e1694ff27a))
* **saves:** save sync v2 service refactoring ([#184](https://github.com/danielcopper/decky-romm-sync/issues/184)) ([#190](https://github.com/danielcopper/decky-romm-sync/issues/190)) ([7eebe41](https://github.com/danielcopper/decky-romm-sync/commit/7eebe41b8bdcf502b39ae3fb83cf39e60368e8bf))
* **saves:** unify save status check — single non-blocking background check ([#201](https://github.com/danielcopper/decky-romm-sync/issues/201)) ([#202](https://github.com/danielcopper/decky-romm-sync/issues/202)) ([3b63893](https://github.com/danielcopper/decky-romm-sync/commit/3b63893eb907fd3552eb9ea01a77b765927a0573))
* **ui:** core-switch warning, controller navigation, BiosFileEntry fix ([#198](https://github.com/danielcopper/decky-romm-sync/issues/198)) ([#212](https://github.com/danielcopper/decky-romm-sync/issues/212)) ([0c7013c](https://github.com/danielcopper/decky-romm-sync/commit/0c7013ca0d3b719e5159dbe7c071cb306ba25dc8))


### Bug Fixes

* **launcher:** replace shell interpolation with env vars and remove download queue ([#118](https://github.com/danielcopper/decky-romm-sync/issues/118)) ([#209](https://github.com/danielcopper/decky-romm-sync/issues/209)) ([732bdbf](https://github.com/danielcopper/decky-romm-sync/commit/732bdbfc94878430cd3d5093652a522802f1f87c))
* **saves:** filter server saves by active_slot in matching logic ([#200](https://github.com/danielcopper/decky-romm-sync/issues/200)) ([#203](https://github.com/danielcopper/decky-romm-sync/issues/203)) ([30b74fb](https://github.com/danielcopper/decky-romm-sync/commit/30b74fbb55f73da1ff07b5d4592c5fd70ab89df8))

## [0.14.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.13.1...decky-romm-sync-v0.14.0) (2026-03-20)


### Features

* **collections:** sync RomM collections to Steam collections ([#106](https://github.com/danielcopper/decky-romm-sync/issues/106)) ([#173](https://github.com/danielcopper/decky-romm-sync/issues/173)) ([16e68d2](https://github.com/danielcopper/decky-romm-sync/commit/16e68d222a5c6896c8cc28b5138c805b26cde345))
* improve default whitelisting for non-Steam game removal ([#137](https://github.com/danielcopper/decky-romm-sync/issues/137)) ([11c02f1](https://github.com/danielcopper/decky-romm-sync/commit/11c02f1fbeddbe193b0f4aeed3e509afc2f07a1f))


### Bug Fixes

* firmware cache + async BIOS on game detail page ([#148](https://github.com/danielcopper/decky-romm-sync/issues/148)) ([7a7f408](https://github.com/danielcopper/decky-romm-sync/commit/7a7f40868931022c2a1dbae8141c7ac5e271ee13))
* **persistence:** add file locking + schema versioning ([#120](https://github.com/danielcopper/decky-romm-sync/issues/120), [#121](https://github.com/danielcopper/decky-romm-sync/issues/121)) ([#153](https://github.com/danielcopper/decky-romm-sync/issues/153)) ([5f13e99](https://github.com/danielcopper/decky-romm-sync/commit/5f13e999c11c3da27c5d4563a6591fec91fd7aa1))
* progressive read timeout for large file downloads ([#139](https://github.com/danielcopper/decky-romm-sync/issues/139)) ([0988e49](https://github.com/danielcopper/decky-romm-sync/commit/0988e4909cef685798cad978956d431a85e3e2fa))

## [0.13.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.13.0...decky-romm-sync-v0.13.1) (2026-03-16)


### Bug Fixes

* code quality fixes — external review, SonarCloud, encapsulation ([#108](https://github.com/danielcopper/decky-romm-sync/issues/108)) ([8dfb215](https://github.com/danielcopper/decky-romm-sync/commit/8dfb21511c7ba54e9ab708a2d374d7f3d3573905))

## [0.13.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.12.0...decky-romm-sync-v0.13.0) (2026-03-15)


### Features

* detect and display RomM server version ([#98](https://github.com/danielcopper/decky-romm-sync/issues/98)) ([561cf0d](https://github.com/danielcopper/decky-romm-sync/commit/561cf0d923791d1535a10689579be8305a3b75ef))
* v47 SaveApi adapter + VersionRouter + bug fixes ([#103](https://github.com/danielcopper/decky-romm-sync/issues/103)) ([cff8709](https://github.com/danielcopper/decky-romm-sync/commit/cff8709d66416b888f7bef2cf37ec6901a67a0ea))


### Bug Fixes

* retry app ID init on boot when backend isn't ready ([#95](https://github.com/danielcopper/decky-romm-sync/issues/95)) ([131279c](https://github.com/danielcopper/decky-romm-sync/commit/131279c071cc9e9f5624833974ca0e6ef584e075))

## [0.12.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.11.0...decky-romm-sync-v0.12.0) (2026-03-12)


### Features

* download button animation with progress fill and state transitions ([#84](https://github.com/danielcopper/decky-romm-sync/issues/84)) ([e70861a](https://github.com/danielcopper/decky-romm-sync/commit/e70861a1e15537bb770a612c737f28beb477ff76))
* Phase 7 RetroAchievements - backend, frontend, and game detail tabs (WIP) ([#86](https://github.com/danielcopper/decky-romm-sync/issues/86)) ([3f6a6f7](https://github.com/danielcopper/decky-romm-sync/commit/3f6a6f71a0016b26044a7ee527afe1be599f49a7))


### Bug Fixes

* controller scrolling through injected game detail content ([#87](https://github.com/danielcopper/decky-romm-sync/issues/87)) ([cd8e4ce](https://github.com/danielcopper/decky-romm-sync/commit/cd8e4ce33e1ea872b8bbc23a73ee2a660f6aa056))
* move HC badge before date in achievement list ([#88](https://github.com/danielcopper/decky-romm-sync/issues/88)) ([ded3ddc](https://github.com/danielcopper/decky-romm-sync/commit/ded3ddc0ae78c5521333064bf511e8108e55443f))
* retry app ID init on boot when backend isn't ready ([#94](https://github.com/danielcopper/decky-romm-sync/issues/94)) ([3e24dc2](https://github.com/danielcopper/decky-romm-sync/commit/3e24dc2e5f9b9571c0ff19924f9796ba1b38dc37))
* review cycle fixes — security, React cleanup, linting, type safety ([#93](https://github.com/danielcopper/decky-romm-sync/issues/93)) ([1ab7dea](https://github.com/danielcopper/decky-romm-sync/commit/1ab7dea319154c8a034ef10a5f5ebc9f0cbb7301))
* Tier 1 bug fixes — correctness, security, state management ([#89](https://github.com/danielcopper/decky-romm-sync/issues/89)) ([6125343](https://github.com/danielcopper/decky-romm-sync/commit/6125343c0a92350605129dcc1b7ee992644a23f4))
* Tier 2 robustness and performance improvements ([#90](https://github.com/danielcopper/decky-romm-sync/issues/90)) ([17bea27](https://github.com/danielcopper/decky-romm-sync/commit/17bea276c72034def77b2415e14c897af19ecce0))
* Tier 3 improvements — caching, serialization, cleanup ([#91](https://github.com/danielcopper/decky-romm-sync/issues/91)) ([a8f93e3](https://github.com/danielcopper/decky-romm-sync/commit/a8f93e3dfd7fea4213da119beacb33cadacb2148))

## [0.11.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.10.1...decky-romm-sync-v0.11.0) (2026-03-09)


### Features

* compact inline status display in QAM main page ([#82](https://github.com/danielcopper/decky-romm-sync/issues/82)) ([d505eb1](https://github.com/danielcopper/decky-romm-sync/commit/d505eb10438ef7b13c8d6d91b02cdfa44d03b548))

## [0.10.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.10.0...decky-romm-sync-v0.10.1) (2026-03-09)


### Bug Fixes

* don't show migration warning on fresh install ([#80](https://github.com/danielcopper/decky-romm-sync/issues/80)) ([c78d703](https://github.com/danielcopper/decky-romm-sync/commit/c78d7033972e21d534dd573138b595c73a9134d3))

## [0.10.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.9.5...decky-romm-sync-v0.10.0) (2026-03-09)


### Features

* delta sync with preview before apply ([#76](https://github.com/danielcopper/decky-romm-sync/issues/76)) ([8060710](https://github.com/danielcopper/decky-romm-sync/commit/80607101e841c7883522d1a42bf7503458be3051))
* frontend error differentiation with user-friendly messages ([#73](https://github.com/danielcopper/decky-romm-sync/issues/73)) ([18ec727](https://github.com/danielcopper/decky-romm-sync/commit/18ec72770be29a14c05e2145bdddef221b90349b))


### Bug Fixes

* download queue pruning and async blocking I/O audit (EXT-3, EXT-5) ([#75](https://github.com/danielcopper/decky-romm-sync/issues/75)) ([75d5cb0](https://github.com/danielcopper/decky-romm-sync/commit/75d5cb03e7ebbf6ed638b8645c9d0828a29dc1e0))
* resolve 8 Dependabot security alerts (minimatch ReDoS, rollup path traversal) ([#78](https://github.com/danielcopper/decky-romm-sync/issues/78)) ([57114c2](https://github.com/danielcopper/decky-romm-sync/commit/57114c28058c38e20ca5e3445c815d89f7a84d8c))

## [0.9.5](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.9.4...decky-romm-sync-v0.9.5) (2026-03-07)


### Bug Fixes

* hide native Steam tabs on RomM game detail pages ([#69](https://github.com/danielcopper/decky-romm-sync/issues/69)) ([4046f1e](https://github.com/danielcopper/decky-romm-sync/commit/4046f1eac1298c9dd7656386c3b85def7ba4dac4))

## [0.9.4](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.9.3...decky-romm-sync-v0.9.4) (2026-03-06)


### Bug Fixes

* resolve defaults/ file paths after lib move to py_modules/ ([#67](https://github.com/danielcopper/decky-romm-sync/issues/67)) ([8ff95b0](https://github.com/danielcopper/decky-romm-sync/commit/8ff95b0006bd15bb785f7b30982a4c1f7c80aec9))

## [0.9.3](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.9.2...decky-romm-sync-v0.9.3) (2026-02-27)


### Bug Fixes

* move lib/ into py_modules/ for Decky CLI packaging ([#65](https://github.com/danielcopper/decky-romm-sync/issues/65)) ([9e89e5e](https://github.com/danielcopper/decky-romm-sync/commit/9e89e5e8874c2b1b19d4ecf3b577ad9772123af4))

## [0.9.2](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.9.1...decky-romm-sync-v0.9.2) (2026-02-27)


### Bug Fixes

* pre-beta review — bug fixes + docs ([#63](https://github.com/danielcopper/decky-romm-sync/issues/63)) ([0e1e271](https://github.com/danielcopper/decky-romm-sync/commit/0e1e2715ecd8ec39afc10b07ff036ae5225df0bf))

## [0.9.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.9.0...decky-romm-sync-v0.9.1) (2026-02-27)


### Bug Fixes

* BIOS detail — all files with per-core annotations ([#60](https://github.com/danielcopper/decky-romm-sync/issues/60)) ([c919348](https://github.com/danielcopper/decky-romm-sync/commit/c9193486cadfa4dc804775b77c194de6b7e13e9d))

## [0.9.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.8.3...decky-romm-sync-v0.9.0) (2026-02-27)


### Features

* core switching UI — per-platform and per-game ([#59](https://github.com/danielcopper/decky-romm-sync/issues/59)) ([50c8987](https://github.com/danielcopper/decky-romm-sync/commit/50c8987cda9bab9ac8b5e197dd42f7c7827a86e4))
* per-core BIOS filtering ([#57](https://github.com/danielcopper/decky-romm-sync/issues/57)) ([171b9d6](https://github.com/danielcopper/decky-romm-sync/commit/171b9d6eb586f8d41d333b14bee0726cec607676))

## [0.8.3](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.8.2...decky-romm-sync-v0.8.3) (2026-02-27)


### Bug Fixes

* BIOS status reporting + RetroDECK path resolution ([#56](https://github.com/danielcopper/decky-romm-sync/issues/56)) ([220df10](https://github.com/danielcopper/decky-romm-sync/commit/220df10ec07538d36ff24813dc890b25e7e16009))
* enforce 0600 permissions on settings.json ([#55](https://github.com/danielcopper/decky-romm-sync/issues/55)) ([921ab48](https://github.com/danielcopper/decky-romm-sync/commit/921ab48fec7fed4474d7a8737af15db0b9bd0f3f))
* restore BIOS badge in game detail PlaySection ([#53](https://github.com/danielcopper/decky-romm-sync/issues/53)) ([f86c867](https://github.com/danielcopper/decky-romm-sync/commit/f86c8675ac8671269d60191b8b5fbf415a39d81e))

## [0.8.2](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.8.1...decky-romm-sync-v0.8.2) (2026-02-25)


### Bug Fixes

* SSL certificate verification + HTTP client consolidation ([#51](https://github.com/danielcopper/decky-romm-sync/issues/51)) ([4a5e4a8](https://github.com/danielcopper/decky-romm-sync/commit/4a5e4a8c96f89bce8f37fdcf1b3818f7025bc70b))

## [0.8.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.8.0...decky-romm-sync-v0.8.1) (2026-02-25)


### Bug Fixes

* remove install status badge, move platform to game info section ([#50](https://github.com/danielcopper/decky-romm-sync/issues/50)) ([36f09b7](https://github.com/danielcopper/decky-romm-sync/commit/36f09b7da8036b2fbdaf4a4a36e9695dbc1d93c0))
* startup state healing — atomic settings, orphan cleanup, tmp pruning ([#48](https://github.com/danielcopper/decky-romm-sync/issues/48)) ([5b635be](https://github.com/danielcopper/decky-romm-sync/commit/5b635be50c3bd0ffde58f82d6d1fbb91670f3b9c))

## [0.8.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.7.0...decky-romm-sync-v0.8.0) (2026-02-25)


### Features

* Phase 5.6 remaining — cache-first game detail, save sync improvements ([#45](https://github.com/danielcopper/decky-romm-sync/issues/45)) ([7d5ca4d](https://github.com/danielcopper/decky-romm-sync/commit/7d5ca4dbf80eeab9141fed314c08614845c5401d))


### Bug Fixes

* sync & download progress bars, cancel sync ([#47](https://github.com/danielcopper/decky-romm-sync/issues/47)) ([27a4aff](https://github.com/danielcopper/decky-romm-sync/commit/27a4affef5e5110ccee073ba00f2d2099a803509))

## [0.7.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.6.0...decky-romm-sync-v0.7.0) (2026-02-25)


### Features

* frontend logging overhaul — log level system with console.* migration ([#42](https://github.com/danielcopper/decky-romm-sync/issues/42)) ([a90ac50](https://github.com/danielcopper/decky-romm-sync/commit/a90ac507d528a54a8b6d9332e0462dba4b402cae))

## [0.6.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.5.0...decky-romm-sync-v0.6.0) (2026-02-24)


### Features

* delete local save files and BIOS files ([#41](https://github.com/danielcopper/decky-romm-sync/issues/41)) ([d460600](https://github.com/danielcopper/decky-romm-sync/commit/d460600eb37166f9b9b23743a59073318706358e))


### Bug Fixes

* gear icon buttons mouse/touch clicks and Properties dialog ([#39](https://github.com/danielcopper/decky-romm-sync/issues/39)) ([55f45ed](https://github.com/danielcopper/decky-romm-sync/commit/55f45ed549c55daf4dc1456eac078419b693f67d))

## [0.5.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.4.0...decky-romm-sync-v0.5.0) (2026-02-23)


### Features

* pre-launch save sync with conflict detection and resolution UI ([#37](https://github.com/danielcopper/decky-romm-sync/issues/37)) ([516b8b1](https://github.com/danielcopper/decky-romm-sync/commit/516b8b15c3340a3b62c6524f4132714721be6a5c))

## [0.4.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.3.0...decky-romm-sync-v0.4.0) (2026-02-23)


### Features

* Phase 5.6 — Restyle game detail page ([#35](https://github.com/danielcopper/decky-romm-sync/issues/35)) ([66e08e8](https://github.com/danielcopper/decky-romm-sync/commit/66e08e8b33d4d88f1b195e94307d13f1b57dcab5))

## [0.3.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.2.1...decky-romm-sync-v0.3.0) (2026-02-21)


### Features

* Phase 5 — save file sync and custom PlaySection ([#34](https://github.com/danielcopper/decky-romm-sync/issues/34)) ([5c24b79](https://github.com/danielcopper/decky-romm-sync/commit/5c24b7964afab9a9f5eb322bd2bb574effe7b7b2))


### Bug Fixes

* Phase 4.5 bug fixes — DangerZone, Remote Play, scoped collections ([#32](https://github.com/danielcopper/decky-romm-sync/issues/32)) ([8f06776](https://github.com/danielcopper/decky-romm-sync/commit/8f067769219a5cf159c956f52315553b3a87115c))

## [0.2.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.2.0...decky-romm-sync-v0.2.1) (2026-02-17)


### Bug Fixes

* rename backend/ to lib/ to avoid Decky CLI build conflict ([#30](https://github.com/danielcopper/decky-romm-sync/issues/30)) ([fee6176](https://github.com/danielcopper/decky-romm-sync/commit/fee61768f19ddb97464bf8fdf90a2912f1dfda10))

## [0.2.0](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.1.6...decky-romm-sync-v0.2.0) (2026-02-17)


### Features

* Phase 4A — SteamGridDB artwork + metadata UX ([#25](https://github.com/danielcopper/decky-romm-sync/issues/25)) ([37c54c8](https://github.com/danielcopper/decky-romm-sync/commit/37c54c8d627ff22edd61fd972d2a0de639dbf0ac))
* Phase 4B — native metadata via store patching ([#27](https://github.com/danielcopper/decky-romm-sync/issues/27)) ([a03e0d2](https://github.com/danielcopper/decky-romm-sync/commit/a03e0d2b0972d65ba3977d33cf1f3f8776b28189))

## [0.1.6](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.1.5...decky-romm-sync-v0.1.6) (2026-02-16)


### Bug Fixes

* bundle py_modules/vdf in repo for Decky CLI builds ([#23](https://github.com/danielcopper/decky-romm-sync/issues/23)) ([6094eae](https://github.com/danielcopper/decky-romm-sync/commit/6094eae94cf5b22d4b01c2b8ae10dcad573fd7b6))

## [0.1.5](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.1.4...decky-romm-sync-v0.1.5) (2026-02-16)


### Bug Fixes

* add requirements.txt for Decky CLI Python dependency bundling ([#19](https://github.com/danielcopper/decky-romm-sync/issues/19)) ([ca0c841](https://github.com/danielcopper/decky-romm-sync/commit/ca0c84152c9de293bedd214f577cf703db1f107d))

## [0.1.4](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.1.3...decky-romm-sync-v0.1.4) (2026-02-16)


### Bug Fixes

* OSK focus loss and test connection blocking ([#17](https://github.com/danielcopper/decky-romm-sync/issues/17)) ([0d10d6c](https://github.com/danielcopper/decky-romm-sync/commit/0d10d6ced410728946e9d63600d87b06a84a543b))

## [0.1.3](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.1.2...decky-romm-sync-v0.1.3) (2026-02-16)


### Bug Fixes

* CI upload when zip already named correctly ([#15](https://github.com/danielcopper/decky-romm-sync/issues/15)) ([523a447](https://github.com/danielcopper/decky-romm-sync/commit/523a44759763c0865a55d62ea7120b4b61621b3b))

## [0.1.2](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.1.1...decky-romm-sync-v0.1.2) (2026-02-16)


### Bug Fixes

* add @rollup/rollup-linux-x64-musl for Decky builder CI ([#13](https://github.com/danielcopper/decky-romm-sync/issues/13)) ([ad5043b](https://github.com/danielcopper/decky-romm-sync/commit/ad5043bb3b9921ca4b3e22330c6fdf3467af791e))

## [0.1.1](https://github.com/danielcopper/decky-romm-sync/compare/decky-romm-sync-v0.1.0...decky-romm-sync-v0.1.1) (2026-02-16)


### Bug Fixes

* add version field to plugin.json for release-please ([#11](https://github.com/danielcopper/decky-romm-sync/issues/11)) ([20272c9](https://github.com/danielcopper/decky-romm-sync/commit/20272c9c7c400fe8580907143f4368d5a9983135))

## 0.1.0 (2026-02-16)


### Features

* Phase 1 — plugin skeleton, settings UI, RomM connection ([#1](https://github.com/danielcopper/romm-library/issues/1)) ([f3ce7c3](https://github.com/danielcopper/romm-library/commit/f3ce7c3bf6fe80484b24649530ec307d4aeede93))
* Phase 2 — sync engine, Steam shortcuts, artwork & collections ([#3](https://github.com/danielcopper/romm-library/issues/3)) ([b6e58ac](https://github.com/danielcopper/romm-library/commit/b6e58ac3b3ab31f9d70f9324e6901fd6a7304c3e))
* Phase 3 — download manager, security hardening, 100 tests ([#6](https://github.com/danielcopper/romm-library/issues/6)) ([fa78b1c](https://github.com/danielcopper/romm-library/commit/fa78b1cff20358702809724862f6e16ee21a6d8a))


### Bug Fixes

* Phase 3.5 bug fixes — BIOS, RetroArch input, Steam Input ([#7](https://github.com/danielcopper/romm-library/issues/7)) ([5f34f2d](https://github.com/danielcopper/romm-library/commit/5f34f2dcd9d62299c3c99914354223e30a45dc2c))
