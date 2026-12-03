# ZH- és beadandóterhelés-tervező

## Cél

Az alkalmazás tantárgyanként nyilvántartja a ZH-kat és beadandókat, javasolt munkasorrendet készít, és jelzi, ha a megadott tanulási kapacitás nem elegendő a határidők betartásához.

## Az első változat funkciói

- Tantárgyak felvétele, listázása és átnevezése.
- ZH-k és beadandók felvétele tantárgyhoz rendelve.
- Határidő, becsült hátralévő munkaórák, fontosság és állapot kezelése.
- Feladat módosítása és készre jelölése.
- Napi tanulási kapacitás megadása a tervezéshez.
- Közelgő feladatok és javasolt sorrend megjelenítése.
- Határidőnkénti kapacitáshiány jelzése és az összesített munkaigényt a rendelkezésre álló idővel összehasonlító diagram.

## Feldolgozási szabály

A számítás bemenete a befejezetlen feladatok listája, egy referencia-időpont és a napi tanulási kapacitás. A referencia-időpontot explicit paraméterként kapja a feldolgozó függvény, így az eredmény ismételhető és tesztelhető.

1. A kész feladatokat kihagyjuk; a lejárt, befejezetlen feladatokat külön listába tesszük.
2. A feladatokat határidő szerint rendezzük. Azonos határidő esetén a nagyobb fontosság, majd az azonosító dönt.
3. Minden határidőnél összegezzük az addig esedékes feladatok hátralévő munkaóráit.
4. Ezt összevetjük az addig rendelkezésre álló tanulási idővel.
5. A kapacitáshiány a szükséges és az elérhető órák különbsége, legalább nulla.

Az első változat dátumokkal és Europe/Budapest szerinti naptári napokkal dolgozik. A referencia napja és a határidő napja is teljes tanulási napnak számít; ez napi szintű becslés, nem órára pontos ütemezés. A korábban lejárt, befejezetlen feladatokat külön listában mutatjuk, hátralévő munkájuk nem része a későbbi határidők terhelésének. Határidőnként külön jelenik meg az aznap esedékes feladatok ideje és a referencia-naptól addig összesen szükséges idő. A kapacitásnak pozitívnak, a hátralévő munkaórának nemnegatívnak kell lennie.

Példa: öt rendelkezésre álló nap napi két órával tíz óra kapacitást jelent. Az ezen időszak végéig esedékes hatórás beadandó és hétórás ZH-felkészülés összesen tizenhárom órát igényel, így a jelzett hiány három óra.

A diagram határidőnként mutatja a referencia-naptól addig szükséges összes időt és a rendelkezésre álló kapacitást. Napi beosztás és heti összesítés a minimumváltozatban nem készül.

## Adatmodell

- `Subject`: azonosító, tantárgynév.
- `Task`: azonosító, tantárgyazonosító, cím, típus (ZH vagy beadandó), határidő, hátralévő munkaórák, fontosság (1–5, alapérték: 1), állapot.

A feladatok és tantárgyak adatbázisban maradnak meg. A kapacitás és a referencia-dátum a tervezési kérés paraméterei. A bemutatókörnyezet fiktív tantárgyakat és feladatokat használ; a saját adatbevitel az alkalmazás része.

## Komponensek és adatút

- `backend/`: FastAPI-végpontok, Pydantic-modellek, feldolgozási és szolgáltatásréteg, SQLAlchemy-adatkezelés.
- `frontend/`: Streamlit-felület, külön API-klienssel és hálózati időkorláttal.
- `maintenance/`: külön indítható, időzített adatbázis-állapotellenőrző és cserevezérlő.
- `tests/`: közös pytest-tesztcsomag.

Adatút: Streamlit → FastAPI → szolgáltatásréteg → adatbázis → API-válasz → Streamlit. A frontend kizárólag az API-n keresztül kezeli az adatokat.

Elkészült alkalmazási végpontok:

- `GET /subjects`, `POST /subjects`, `PATCH /subjects/{subject_id}`
- `GET /tasks`, `POST /tasks`, `PATCH /tasks/{task_id}`
- `POST /planning/analyze`

## Programozási paradigmák

- Procedurális: a tervezési munkafolyamat és az adatbáziscsere függvényekre bontott lépései.
- Funkcionális: tiszta függvények a sorrend és a kapacitáshiány számításához; nincs adatbázis- vagy hálózati művelet és bemenetmódosítás.
- Objektumorientált: saját `PlanningService` osztály az adatlekérés és a feldolgozási műveletek összehangolására, valamint saját karbantartó vezérlőosztály.

## Tesztelés

A közös tesztcsomag legalább három egységtesztfüggvényt és egy külön API-integrációs tesztfüggvényt tartalmaz, legalább egy paraméterezett egységteszttel.

Ellenőrzendő esetek:

- Elegendő kapacitás, pontosan kitöltött kapacitás és túlterhelés.
- Azonos határidők, lejárt feladatok, kész feladatok és üres feladatlista.
- Hibás óraszám és kapacitás.
- Karbantartásnál átmeneti szolgáltatói hiba, hiányzó vagy sérült mentés, illetve félbeszakadt létrehozás utáni újrafuttatás, helyettesített szolgáltatói válaszokkal.
- Valódi API → feldolgozás → elkülönített tesztadatbázis → válasz útvonal, a tárolt állapot ellenőrzésével.

A még elkészítendő GitHub Actions workflow ugyanezt a tesztcsomagot fogja futtatni. A README-ben egy szándékosan előidézett hibához tartozó sikertelen és a javítást követő sikeres CI-futást is dokumentálni kell. A hibás változat nem kerülhet az éles telepítésbe.

## Felhős telepítés és karbantartás

A frontend Streamlit Community Cloudra, a backend Renderre lesz telepítve. A felhős adatbázis szolgáltatóját az API-val végrehajtható példánycsere és a tényleges csomagkorlátok ellenőrzése után választjuk ki. Helyi fejlesztéshez PostgreSQL-t, tesztekhez SQLite-ot használunk; a telepített adatbázis külön, szolgáltatói API-val kezelhető erőforrás lesz.

A karbantartó program követelményei:

- Konfigurálható időzítés és valódi aszinkron szolgáltatói API-hívás.
- Kijelölt erőforrásokra korlátozott, előzetesen engedélyezett csere.
- Backendoldali írástiltás, folyamatban lévő írások befejezésének megvárása és végső mentés.
- Tartós mentés és futási állapot, a forrásadatbázistól és a backendtől függetlenül.
- Új adatbázispéldány létrehozása, visszaállítás és tartalmi ellenőrzés, a tervezési szabály azonos eredményével.
- Backend-konfiguráció átvezetése API-val, telepítés ellenőrzése, adat-visszaolvasás és ellenőrzött próbaírás.
- Egyszerre egy csere, időkorlátos műveletek, korlátozott újrapróbálkozás és biztonságosan folytatható részleges futás.
- Egy tényleges, dokumentált felhős cserepróba; a szimulált tesztek ezt nem helyettesítik.

Egy aktív példányt engedő csomagnál a forrás törlése előtt ugyanazzal a visszaállító művelettel ellenőrizni kell a mentést elkülönített céladatbázisban, és a konkrét forrás törléséhez engedély szükséges. Az indítószkript csak az ellenőrzést indítja, a példánycserét önmagában nem engedélyezi.

## Dokumentáció és konfiguráció

Készül README, verziókat rögzítő `requirements.txt`, `.env.example`, `.gitignore`, GitHub Actions-konfiguráció és a három komponens indítását segítő szkript. A README tartalmazza a telepítést, indítást, leállítást, adatforrásokat, konkrét paradigmamegvalósításokat, tesztelést, felhős eléréseket, karbantartást, két–három tervezési döntést és az AI-használat ellenőrzését. Titkok nem kerülhetnek a tárolóba, a felületre vagy a naplóba.

## Korlátok és későbbi bővítések

Az első változat egy felhasználóval és egyenletes napi kapacitással számol. Az órabecslések felhasználói adatok; a terv nem garantálja a teljesítést. Nincs naptárszinkronizálás, automatikus intézményi adatimport vagy összetett órarendi optimalizálás.

Később napi eltérő kapacitás, értesítések vagy Docker Compose-környezet adható hozzá. Ezek nem feltételei az első változat elkészülésének.

## Megvalósítási sorrend

1. A feldolgozási szabály és az adatmodell megvalósítása, egységtesztekkel.
2. Backend és adatbázis, valódi API-integrációs teszttel.
3. Streamlit-felület, hibakezelés és terhelési diagram.
4. Helyi indítás, konfiguráció, dokumentáció és CI.
5. Szolgáltatói lehetőségek ellenőrzése és felhős telepítés.
6. Karbantartó program, hibaesetek tesztjei és dokumentált felhős cserepróba.
