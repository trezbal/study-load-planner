# Felhős adatbáziscsere · 2026. december 15.

**Eredmény:** a FastAPI-backend átállt az új Render PostgreSQL 17 Free példányra Frankfurtban. Az írástiltás megszűnt, az új példány állapota `available` lett. A backend az átállás után ugyanazt a 3 tantárgyat és 2 feladatot adta vissza, mint a végső mentés. A próbaírás és a visszagörgetés is sikerült.

## Indítás és megszakítás

A helyi vezérlő előre engedélyezett, egyszeri karbantartást indított a [`--swap-at` paranccsal](../README.md#előellenőrzés-és-egyszeri-engedély). Az [ütemező](../maintenance/scheduler.py) a tervezett időpontig kilencszer kérte le a forrás állapotát az [aszinkron Render-klienssel](../maintenance/providers/render.py). Mind a kilenc válasz `available` állapotot jelzett.

A munkaterület egyetlen aktív Free példányt engedett. Ezért a vezérlő az írások leállítása után végső mentést készített, és azt egy külön helyi PostgreSQL-konténerben ellenőrizte. Csak a sikeres próba és a forrásadatok újbóli összevetése után törölte a régi példányt.

A Render utótagot adott az új adatbázis belső nevéhez. Az eredeti ellenőrzés pontos egyezést várt, ezért a vezérlő `creating` állapotban megállt. A `--check-target` 11:00:42-kor csak a `databaseName` mező eltérését jelezte. A javítás után 11:03:24-kor ugyanez az ellenőrzés már azonosította az elérhető célt.

A [javított vezérlő](../maintenance/controller.py) a `--resume` paranccsal, az eredeti forrás engedélyével folytatta a mentett futást. A [folytatási logika](../maintenance/recovery.py) a futás egyedi neve alapján azonosította a példányt, majd rögzítette a tényleges belső nevet. Nem indított újabb törlést vagy létrehozást. A backend átállításakor külön ellenőrizte a régi és az új adatbázis nevét.

## Szűrt futási napló

A két helyi naplóban azonos futásazonosító szerepelt. Az alábbi kivonatban a közös azonosító rövidítve `0afacca9`. Az időpontok budapesti helyi időben (CET, UTC+1) szerepelnek. Az események leírása rövidített. A két külön diagnosztikai parancs eredménye fent olvasható.

### Időzített indítás

| Idő | Esemény |
| --- | --- |
| 10:47:59,925 | Az ütemező naplózta az egyszeri karbantartás tervezett kezdetét. |
| 10:48:00,891 – 10:49:59,786 | Kilenc sikeres állapotlekérdezés, az utolsó az esedékességkor. |
| 10:50:04,338 | Az előellenőrzés sikerült. |
| 10:50:04,344 | `started` · A futás állapota lemezre került. |
| 10:50:04,349 | `locking` · Az írástiltás bekapcsolása megkezdődött. |
| 10:50:05,739 | Elindult a backend telepítése. |
| 10:50:44,121 | Elkezdődött a várakozás a korábbi backend leállására. |
| 10:56:44,281 | `locked` · A vezérlő ellenőrizte az írástiltást. |
| 10:56:46,041 | `backed_up` · Elkészült a végső mentés. |
| 10:56:46,134 | Elindult a próbavisszaállítás külön PostgreSQL-konténerben. |
| 10:56:48,167 | A helyi próba sikerült, 3 tantárgy és 2 feladat helyreállt. |
| 10:56:49,361 | A forrás API-válaszai egyeztek a mentéssel. |
| 10:56:49,415 | `deleting` · Elindult az engedélyezett törlés. |
| 10:56:50,567 | A Render visszaigazolta a törlést. |
| 10:56:50,570 | `deleted` · A törlés befejezése rögzítve. |
| 10:56:50,642 | `creating` · Az új példány létrehozása megkezdődött. |
| 10:56:53,292 | **ERROR** · A válaszban eltérő beállítás szerepelt. A program megállt, és az állapot ellenőrzését kérte. |

### Ugyanazon futás folytatása

| Idő | Esemény |
| --- | --- |
| 11:05:18,979 | `created` · A meglévő új példány azonosítóját a vezérlő elmentette. |
| 11:05:19,795 | `ready` · Az új PostgreSQL-példány elérhető. |
| 11:05:20,312 | `restoring` · Elindult a végső mentés visszatöltése. |
| 11:05:21,579 | `restored` · A visszaállítás és a tartalmi ellenőrzés sikerült. |
| 11:05:21,582 | `switching` · A backend átállítása megkezdődött. |
| 11:05:22,847 | Elindult a telepítés az új adatbázis-kapcsolattal. |
| 11:05:45,699 | A backend az új adatbázist használta, az írástiltás aktív maradt. |
| 11:05:45,717 | `switched` · Az átállást a vezérlő rögzítette. |
| 11:05:45,905 | A `GET /subjects` és a `GET /tasks` tartalma egyezett a mentéssel (3 tantárgy, 2 feladat). |
| 11:05:46,734 | A próbaírás és a visszagörgetés sikerült aktív írástiltás mellett. |
| 11:05:46,737 | `verified` · Az új aktív példány és a sikeres ellenőrzés rögzítve. |
| 11:05:46,738 | `unlocking` · Az írástiltás feloldása megkezdődött. |
| 11:05:47,959 | Elindult a telepítés a normál működéshez. |
| 11:06:10,494 | `done` · A vezérlő ellenőrizte a feloldást és az adatbázis-kapcsolatot. |
| 11:06:11,300 | Az ütemező az új aktív példányt ellenőrizte. Állapota `available`, lejárata 2027. január 14. 09:56:51 UTC. |

## Külön utóellenőrzés

11:12:57-kor a `--db-info` az új frankfurti Free példányt jelezte. A helyi kapcsolati beállítások frissítése után a `--backup` új mentést készített az aktív adatbázisból. 11:13:31-kor a helyi próbavisszaállítás igazolta a 3 tantárgy, a 2 feladat, a kapcsolatok, a terhelésszámítás és az új azonosítók helyességét.

A [megszakítást reprodukáló automatizált teszt](../tests/integration/test_controller.py) külön ellenőrzi, hogy a folytatáskor a vezérlő elfogadja a korábbi állapotfájlt, és a már rögzített célnév későbbi változásakor leáll.
