# Skat: radarens skatteestimat

Fanen *Tax* på siden [Portfolio](/portfolio) viser et skøn over den danske skat, som dine egne handler i radaren giver for et indkomstår: pr. konto og pr. person. Den bygger på reglerne i [Dansk skat for investorer](laerebog/skat), og metoden er beskrevet i kapitlets afsnit [Sådan gør radaren](laerebog/skat#sådan-gør-radaren).

> **Bemærk:** Det er et estimat ud fra radarens egne tal, ikke skatterådgivning. Din årsopgørelse og din mæglers indberetning er det, der gælder. Brug fanen til at forstå, hvor skatten kommer fra, og til at tjekke, at intet er glemt.

## Hvad fanen viser

Øverst vælger du indkomståret (*Income year*). Derunder står en gul boks med forbeholdet, den dato satserne for året sidst er tjekket mod skat.dk, og links til kilderne. Resten af fanen læses ovenfra og ned: hvad skatten er, hvad du skal gøre, hvordan resultatet opstår, og hvordan det ser ud pr. papir og pr. depot.

### Overblikket

En flise for hver skattepulje:

- **Aktieindkomst** for hver person (alle personens konti med frie midler tilsammen, fordi gennemsnitsmetoden og aktieindkomsten opgøres pr. person, ikke pr. depot).
- **Kapitalindkomst** for hver person: lager på fonde uden for positivlisten og deres udbytte.
- **Hver aktiesparekonto og pensionskonto** for sig ({{tax:2026.ask.rate|pct}} på aktiesparekontoen, {{tax:2026.pension.pal_rate|pct}} PAL-skat på pension).

Hver flise viser skatten så sikkert, som den kan:

| Mærke | Betyder |
|---|---|
| *Estimate* | Alt, der skal til, er kendt |
| *At most* | Det fremførte fra tidligere år er ukendt, så radaren regner med 0. Fremførte tab kan kun sænke skatten, så den er højst så stor |
| *At least* | Kurserne viser et udbytte, du ikke har bogført, så radaren regner kun med de bogførte. Mere udbytte kan kun hæve skatten |
| *Not known yet* | Mere end én slags oplysning mangler, eller en beholdning mangler sin beskatning: så kan radaren ikke engang sætte en grænse |

Antagelsen står, når du holder musen over mærket. Er året ikke slut, siger en flise, hvilken dag værdierne er fra: lagerdelen og årets resultat flytter sig indtil 31. december, mens realiserede salg ligger fast.

### Det skal du gøre (*What to do*)

Alt det, der står i vejen for et præcist tal, samlet ét sted og sorteret efter, hvad det gør ved estimatet:

- ***Blocks the estimate***: uden det er der ingen skat for puljen. Typisk det fremførte fra din årsopgørelse (se [Det, du selv skal angive](#det-du-selv-skal-angive)), som du skriver direkte i rækken, eller en beholdning, radaren ikke kan afgøre beskatningen af: skriv ISIN-koden, eller vælg beskatningen.
- ***Makes it imprecise***: skatten vises som højst eller mindst. Typisk et udbytte, kurserne viser, men som ikke er bogført. Rækken har ex-datoen, antallet du ejede, og et skøn over beløbet ud fra kursfaldet på ex-dagen, før udbytteskat. Ret beløb og dato til det, der står på din mæglers udbyttenota, og tryk *Book it*: så gemmes en udbytterække på kontoen.
- ***Good to know***: intet at rette, fx at banken selv afregner aktiesparekontoens skat, så du intet skal skrive på forskudsopgørelsen for den.

En række forsvinder, når den er rettet, og flisen øverst skifter mærke.

### Sådan opstår resultatet

For hver person en trappe fra årets beløb til aktieindkomsten: gevinster på solgte aktier, udbytte og lagergevinst på positivlistefonde, minus de tab på børsnoterede aktier, der modregnes, lagertab på positivlistefonde og fremført negativ aktieindkomst. Er resultatet negativt, løftes det til 0, fordi det fremføres i stedet for at blive beskattet. Under trappen står skatten med den lave og den høje sats omkring progressionsgrænsen ({{tax:2026.share_income.progression_limit}} kr. i 2026), hvor meget tab der var (årets plus det fremførte), og hvad der føres videre til næste år: det er det tal, næste års årsopgørelse bør vise. Er det fremførte ukendt, er trappen regnet med 0 fremført, og det står over den.

For en aktiesparekonto eller pensionskonto er trappen kontoens afkast: værdien ved årets slut, minus værdien ved årets start, minus indbetalinger, plus udbetalinger.

### Pr. papir

En række for hvert papir og hver konto med frie midler, sorteret med det, der kostede mest, først:

- ***Taxed***: *taxed when sold* (realisationsbeskattet: en aktie eller en dansk udloddende fond), *taxed every year* (lagerbeskattet fond) eller *unknown*.
- ***Realised***: årets gevinst eller tab ved salg efter gennemsnitsmetoden og antal salg. Klik på rækken for at se hvert salg med provenu og anskaffelsessum.
- ***Lager***: årets lagergevinst for en fond.
- ***Dividends***: det bogførte beløb, der er sat ind på kontoen, og hvor mange udbytter der mangler.
- ***Held***, ***Cost***, ***Value*** og ***Unrealised***: for en aktie, du stadig ejer, antal, gennemsnitlig anskaffelsessum, værdi og den urealiserede gevinst. Den beskattes først, når du sælger, og er derfor ikke med i årets skat.
- ***Counts this year***: det, papiret lægger til årets grundlag, med udbytte før den tilbageholdte skat. Summen er udgangspunktet for trappen ovenfor og stemmer med årets beløb, også når *Dividends* viser det krediterede beløb.

### Sammenlign med din mægler

For hver konto med frie midler er der et felt *compare with your broker*. Det viser kontoens resultat for året, som en mægler typisk viser det (værdien nu minus værdien 1. januar, minus køb, plus salg og bogført udbytte), og broen til skattetallet: det realiserede, lager på fonde, ændringen i det urealiserede og en rest.

Forskellen er vigtig at forstå. Skatten regner et salg mod det, du gav (gennemsnitsmetoden), mens årets resultat starter fra værdien 1. januar. Et tab, der allerede var sket 31. december, kommer derfor med i årets skat, når du sælger, men ikke i årets resultat. En gevinst, du stadig ejer, er det omvendte.

Skriv din mæglers tal i feltet, og vælg, hvad det er (*Result this year*, *Realised this year* eller *Account value today*). Radaren viser sit tilsvarende tal og forskellen, og en liste over de typiske årsager: handler, der mangler eller ligger i et andet depot, en beholdning, der ikke stemmer, en anden opgørelse (FIFO eller værdien 1. januar), valutakurser og udbytte eller gebyrer, der ikke er bogført. Tallet gemmes kun i din browser.

> **Tip:** Samler én konto i radaren flere depoter (fx en hos Saxo og en i en anden bank), kan den ikke sammenlignes med én mægler. Opret en konto pr. depot med samme ejer og flyt handlerne derhen (se [Flyt rækker til en anden konto](brugervejledning/portefolje#flyt-rækker-til-en-anden-konto)). Skatten ændrer sig ikke, fordi gennemsnittet regnes pr. person, men hvert depot kan nu sammenlignes med sin egen mægler.

Et beløb, der ikke kan regnes (en manglende kurs eller valutakurs), står som –, aldrig som 0. Hold musen over det for at se hvorfor.

## Felterne på forskuds- og årsopgørelsen

Under tabellen pr. papir viser fanen *fields on the forskuds- and årsopgørelse*: årets beløb sat ind i felterne (rubrikkerne) i afsnittet *Aktier og værdipapirer*, i skemaets rækkefølge. Felterne er de samme på forskudsopgørelsen og årsopgørelsen. Til årsopgørelsen kan du sammenligne med det, banken har indberettet. Til forskudsopgørelsen for næste år er årets tal et udgangspunkt: ret dem til det, du venter at sælge og få i udbytte næste år. Klik på et felt for at se, hvilke salg, udbytter og lagerbeløb det består af.

Hvert beløb lægges i ét felt efter tre ting: beskatningen (aktie, fond på positivlisten, dansk udloddende fond), landet i ISIN-koden (DK eller et andet land) og om kontoen er et dansk depot.

| Felt | Det, radaren lægger i feltet |
|---|---|
| 501 | Udbytte før udbytteskat af danske aktier og fonde i dansk depot |
| 505 | Det samme uden for dansk depot |
| 502 | Realiseret gevinst og tab på danske aktier og danske udloddende fonde |
| 345 | Lager på danske fonde på positivlisten |
| 509 | Udbytte før udbytteskat af udenlandske aktier og fonde i dansk depot |
| 503 | Udenlandsk udbytte uden for dansk depot, og udbytte fra lande, SKAT nævner særskilt (Grønland, Kenya, Malaysia, Spanien) |
| 540 | Udenlandsk udbytteskat på udbytterne i felt 509 |
| 539 | Udenlandsk udbytteskat uden for dansk depot |
| 504 | Realiseret gevinst og tab på udenlandske aktier |
| 375 | Lager på udenlandske fonde på positivlisten (de fleste UCITS-ETF'er, ISIN fra IE eller LU) |
| 849 | Tab på børsnoterede aktier, der føres ind i året fra tidligere år |

Et tab står med minus, som skemaet beder om. Et felt, der intet indeholder, står med 0.

- **Ikke i radaren**: felt 310, 312, 313, 314, 316, 624 og 890 gælder unoterede aktier, provision fra en rådgiver og tab fra 2002–2005. Radaren holder kun børsnoterede papirer, så de står som ikke i radaren, ikke som 0. Har du sådanne indtægter, skriver du dem selv.
- **Mangler**: kan et beløb ikke placeres eller kendes, står feltet som *missing* med årsagen, og det, du skal gøre, står under *What to do*. Det sker, når et papir mangler ISIN-kode, når kontoens depot ikke er angivet, når et udbytte mangler den tilbageholdte skat, eller når en gevinst ikke kan regnes. Et felt viser aldrig en delsum.
- **Spansk udbytte og de andre lande i felt 503**: skatten, der er tilbageholdt, hører til et andet felt; fanen nævner beløbet under tabellen. SKAT skriver "fx" om landene, så listen kan være længere. Den står i `config/tax_dk.yaml`.
- **Fonde uden for positivlisten** er kapitalindkomst og hører ikke til disse felter. Fanen viser beløbet under tabellen.
- **Aktiesparekontoen** har intet felt: banken afregner skatten og trækker den fra kontoen.
- **Danske akkumulerende fonde**: radaren regner alle danske fonde på positivlisten som investeringsselskaber med lager (felt 345). Er fonden en akkumulerende investeringsforening, der ikke er et investeringsselskab, hører gevinsten i felt 502. Det står i fondens faktaark.

## Sådan regner radaren

- **Beløb i kroner.** Hver handel omregnes med sin egen valutakurs (feltet *DKK per …*), ellers med Yahoos kurs den dag, som på [Afkast over tid](brugervejledning/afkast). Værdierne ved årets start og slut er lukkekursen den sidste handelsdag, ikke de udbyttejusterede kurser: udbytte er indkomst for sig.
- **Gennemsnitsmetoden** regnes i kroner på tværs af en persons konti med frie midler. Kurtage ved køb lægges til anskaffelsessummen, kurtage ved salg trækkes fra provenuet. Køb på aktiesparekontoen påvirker ikke gennemsnittet.
- **Lager** for en fond: værdien ved årets slut plus det, salg har indbragt, minus værdien ved årets start og det, køb har kostet.
- **Aktiesparekonto og pension**: afkastet er værdien ved årets slut minus værdien ved årets start, minus indbetalinger, plus udbetalinger. Udbytte er med i værdien.
- **Klassificering pr. år.** En aktie er realisationsbeskattet aktieindkomst. En fond, hvis ISIN står på det års positivliste, er lagerbeskattet aktieindkomst; en udenlandsk fond, der ikke gør, er lagerbeskattet kapitalindkomst. Forlader en ETF listen, skifter den derfor beskatning i det år, den forsvinder, og på en aktiesparekonto får du en advarsel.
- **Fremførsel** regnes fra kontoens første år: negativ skat på aktiesparekonto og pension, tab på børsnoterede aktier og negativ aktieindkomst pr. person. Har et tidligere år ingen satser, kendes det fremførte ikke, og året viser grundlaget uden skat, indtil du skriver beløbene fra din årsopgørelse ind under *Losses carried in* (se nedenfor). De erstatter radarens egen optælling fra det år.
- **Udbytte** tæller før den tilbageholdte skat: det beløb, du har bogført, plus *Tax withheld*. Er skatten ikke skrevet ind, tæller det bogførte beløb, og felterne for udbytte står som manglende. Radaren kan se på kurserne, hvornår en aktie er gået ex-udbytte. Ejede du den dagen før på kontoen, og er der ikke bogført et udbytte på samme konto fra en uge før til 45 dage efter, står udbyttet som ukendt, og noten nævner aktien, kontoen og datoen. En ex-dag, der er yngre end 45 dage, er måske ikke udbetalt endnu og tælles ikke med.
- **Negativ kapitalindkomst** giver ingen skat her. Den sænker skatten af din øvrige indkomst med et beløb, der afhænger af den indkomst, så den regnes ikke med.

Satserne står i `config/tax_dk.yaml`, ét afsnit pr. år, hvert tal med kilde og den dato, det er tjekket. Et år uden tjekkede satser viser beløbene, men ingen skat: radaren låner aldrig et andet års tal af sig selv. Et år kan også være *antaget* (`assumed_from: 2026`): så regnes der med det andet års tal, og fanen siger, at de ikke er tjekket. Sådan står 2027, til satserne er tjekket.

## Det, du selv skal angive

Åbn *Who owns what, rates and losses carried in* nederst på fanen:

- **Accounts**: hvilken person hver konto tilhører. Alle rigtige konti tilhører *Me*, indtil du ændrer det. Har du og en partner hver jeres frie midler, så opret en person mere med `radar tax person add Navn` og flyt kontoen.
- **Rate on capital income**: din marginale skat på kapitalindkomst i procent. Den afhænger af resten af din indkomst, så radaren gætter den ikke; uden den vises kapitalindkomsten uden skat.
- **Losses carried in**: det, din årsopgørelse for året før fører ind i et år. Vælg året, beløbet føres ind i, puljen (*ASK: negative tax*, *Pension: negative tax*, *Listed-share loss* eller *Negative share income*), kontoen eller personen og beløbet i kroner. Beløbet erstatter radarens egen optælling fra det år, så din seneste årsopgørelse er nok, også når dine handler i radaren går længere tilbage end satserne. Fremføres der intet, så skriv 0: det er også et svar. For en person gælder et beløb for begge puljer; den, du ikke skriver, fører 0 ind.

Det fremførte kan du også skrive direkte under *What to do*, hvor året, puljen og ejeren er udfyldt.

Ved hver konto med frie midler vælger du også **depot**: *Danish depot* for en dansk bank eller mægler (Saxo, Nordnet, Danske Bank og lignende) eller *foreign depot*. Det afgør, om udbytte står i felt 501 og 509 eller i 505 og 503. Radaren gætter det ikke. Det samme kan gøres med `radar tax depot KONTO dk`.

Ved et udbytte skriver du **Tax withheld**: den skat, der er trukket, i kroner, fra udbyttenotaen (0, hvis der ikke er trukket noget). *Amount* er det, der er sat ind på kontoen. Har din mæglers fil en kolonne med udbytteskat (fx *Udbytteskat* eller *Withholding tax*), læser importen den.

En beholdning, radaren ikke kan afgøre beskatningen af, retter du under *What to do*: skriv ISIN-koden (så positivlisten kan tjekkes), eller vælg beskatningen. En dansk fond uden for positivlisten skal du selv angive som *Danish distributing fund*, hvis den er udloddende. Det samme kan gøres med `radar tax isin SYMBOL ISIN` og `radar tax classify SYMBOL KLASSE`.

ISIN-koder hentes automatisk, første gang en beholdning ses: fra din import (den kode, din mægler brugte), fra `universe.yaml` og fra *Discover*-scannerens liste over fonde på positivlisten. En kode, du selv har skrevet, bliver aldrig overskrevet.

## Fra kommandolinjen

| Kommando | Hvad den gør |
|---|---|
| `uv run radar tax year 2026` | Estimatet for året med det, du skal gøre, først; `--json` giver det samme som fanen, `--portfolio` og `--person` afgrænser |
| `uv run radar tax classify [--unknown]` | ISIN, kilde og klasse i året for det, dine rigtige konti har handlet (ikke simuleringer) |
| `uv run radar tax isin SYMBOL ISIN` | Sæt en ISIN-kode |
| `uv run radar tax classify SYMBOL stock\|pl_fund\|fund\|dk_distributing\|auto` | Sæt beskatningen (`auto`: ud fra ISIN og positivlisten igen) |
| `uv run radar tax person list\|add\|set` | Personer, deres sats på kapitalindkomst (`--capital-rate 0.37`) og konti (`--account`) |
| `uv run radar tax opening list\|add\|remove` | Fremførte tab fra din årsopgørelse (`--amount 0`: intet fremført) |
| `uv run radar tax depot KONTO dk\|foreign\|unset` | Om kontoen er et dansk depot (afgør felterne for udbytte) |

## Hvad radaren regner med, og hvad den ikke gør

**Med:**

- Gennemsnitsmetoden i kroner pr. person over konti med frie midler, med kurtage ved køb og salg
- Beløbene i felterne på forskuds- og årsopgørelsen for børsnoterede aktier og fonde
- Lagerbeskatning af fonde på og uden for positivlisten, år for år efter det års liste
- Aktiesparekontoen og pension som ét lagerbeskattet regnskab med fremført negativ skat
- Tab på børsnoterede aktier modregnet i gevinst, udbytte og lagergevinst på positivlistefonde, resten fremført
- Progressionsgrænsen for aktieindkomst
- Danske udloddende fonde, når du har angivet dem

**Ikke med:**

- Overførsel af uudnyttet progressionsgrænse eller tab mellem ægtefæller
- Unoterede aktier, obligationer og anden kapitalindkomst uden for radaren
- Udenlandsk kildeskat som nedslag i skatten: den vises i felt 540 og 539, men trækkes ikke fra radarens skattetal. Skønnet over ikke-bogført udbytte under *What to do* er før skat
- Skatteværdien af negativ aktieindkomst mod anden skat: den vises kun som fremført
- Betingelserne for at få fradrag for tab (rettidig indberetning til SKAT)
- Lukning af en aktiesparekonto og skat ved udbetaling af pension
- Alt fra før dine første handler i radaren, ud over de fremførte tab, du selv angiver

> **Tip:** Trækker din bank aktiesparekontoens skat fra kontoen i januar, så bogfør den som en udbetaling (*Withdrawal*), ikke som et gebyr. Et gebyr tæller som et tab i kontoens afkast. Fanen advarer, når en gebyrrække i januar ligner skatten.
