"""Podstrony SEO: jedna strona na funkcje i jedna na przejscie z innego programu.

Kazda strona: slug (adres), title/desc (Google), h1, lead, kolor (k1..k8), sekcje (tytul, tekst, punkty),
pytania (FAQ, trafiaja tez do danych schema.org FAQPage). Pisz tylko to, co program naprawde robi
(zrodlo: docs/wiedza/moduly). Bez danych klientow.
"""

PODSTRONY = [
    dict(
        slug="funkcje/faktury-ksef",
        menu="Faktury i KSeF",
        title="Program do faktur z KSeF dla małej firmy · Sygnavo",
        desc="Faktury VAT, VAT marża, proformy, zaliczkowe i korekty wysyłane do KSeF jednym kliknięciem. Przypomnienia "
             "o płatności i raport dla księgowej. Start 0 zł.",
        eyebrow="Faktury i KSeF",
        h1="Program do faktur z KSeF",
        lead="Wystawiasz fakturę w minutę, wysyłasz ją do KSeF jednym kliknięciem i od razu widzisz ją "
             "na karcie klienta i w raporcie dla księgowej.",
        kolor="k1",
        sekcje=[
            ("Wszystkie rodzaje faktur", "Faktura VAT, faktura VAT marża, proforma i zaliczkowa. Korektę i fakturę końcową robisz "
             "jednym przyciskiem z istniejącej faktury.", [
                "Nabywca uzupełnia się sam po NIP (GUS i biała lista VAT)",
                "Produkty podpowiadają się w trakcie pisania",
                "Ceny netto albo brutto, kwota słownie i PDF gotowy do wysłania",
                "Szkic zapisujesz bez numeru i kończysz później",
            ]),
            ("Wysyłka do KSeF", "Na wystawionej fakturze klikasz Wyślij do KSeF. Po chwili program pokazuje numer "
             "KSeF, a XML i UPO możesz pobrać. Kilka faktur wyślesz naraz z listy.", [
                "Logowanie tokenem KSeF albo certyfikatem",
                "Token i klucz zapisane w postaci zaszyfrowanej",
                "Filtr „KSeF: do wysłania” pokazuje, co jeszcze nie poszło",
            ]),
            ("Faktura VAT marża", "Dla komisów, handlu autami i towarami używanymi. Program sam liczy VAT "
             "od marży, a na PDF zamiast kwoty VAT jest adnotacja o procedurze marży.", [
                "Procedury: towary używane, dzieła sztuki, przedmioty kolekcjonerskie i antyki, biura podróży",
                "VAT od marży liczony automatycznie (marża × 23/123)",
                "Osobna numeracja faktur marża i korekty marży",
                "Wysyłka do KSeF i osobny wiersz marży w raporcie dla księgowej",
            ]),
            ("Mniej pracy co miesiąc", "Klient dostaje przypomnienie, gdy minie termin płatności. W planie Firma faktury za abonament, "
             "najem czy serwis wystawiają się same.", [
                "Faktury cykliczne i umowy z automatyczną fakturą (od planu Firma)",
                "Jedna faktura z kilku dokumentów WZ",
                "Raport sprzedaży dla księgowej w PDF i CSV",
            ]),
        ],
        pytania=[
            ("Czy mogę wystawiać faktury do KSeF w darmowym planie?",
             "Tak. Plan Start za 0 zł obejmuje jedną osobę i do 5 faktur w miesiącu, razem z wysyłką do KSeF."),
            ("Czego potrzebuję, żeby podłączyć KSeF?",
             "Tokenu KSeF albo certyfikatu KSeF dla NIP Twojej firmy. Oba wygenerujesz w Aplikacji Podatnika "
             "KSeF Ministerstwa Finansów. W Sygnavo wklejasz token albo wgrywasz certyfikat w Ustawieniach."),
            ("Jak poprawić wysłaną fakturę?",
             "Wystawiasz korektę z tej faktury. Korekta też trafia do KSeF."),
        ],
    ),
    dict(
        slug="funkcje/koszty-ksef",
        menu="Faktury kosztowe z KSeF",
        title="Faktury kosztowe z KSeF w jednym miejscu · Sygnavo",
        desc="Faktury zakupowe same pobierają się z KSeF. Sprawdzasz je w jednym folderze, dodajesz skan, "
             "a konto sprzedawcy sprawdza się na białej liście VAT.",
        eyebrow="Koszty",
        h1="Faktury kosztowe same przychodzą z KSeF",
        lead="Nie szukasz faktur w mailach. Każda faktura, na której Twoja firma jest nabywcą, trafia do "
             "folderu Do weryfikacji, a księgowa dostaje gotowy raport.",
        kolor="k2",
        sekcje=[
            ("Sprawdzanie krok po kroku", "Otwierasz najstarszą fakturę, po lewej widzisz jej czytelny podgląd, "
             "po prawej dane. Zweryfikuj i dalej otwiera następną.", [
                "Foldery Do weryfikacji, Zweryfikowane, Nieopłacone i Odrzucone",
                "Widać, kto i kiedy sprawdził fakturę",
                "Wygodne także na telefonie",
            ]),
            ("Biała lista przed przelewem", "Przy niezapłaconej fakturze program sprawdza, czy konto z faktury "
             "jest na białej liście VAT sprzedawcy, i ostrzega, gdy go tam nie ma.", []),
            ("Faktury spoza KSeF", "Fakturę z zagranicy albo paragon dodasz ręcznie ze skanem. Nazwa sprzedawcy "
             "uzupełnia się sama po NIP.", [
                "Załączniki PDF i zdjęcia do 25 MB",
                "Raport kosztów dla księgowej w PDF i CSV",
                "Dostęp dla księgowej za 0 zł",
            ]),
        ],
        pytania=[
            ("Jak często faktury kosztowe pobierają się z KSeF?",
             "Same, co kilka godzin. Możesz też pobrać je od razu przyciskiem Pobierz z KSeF."),
            ("Czy księgowa musi płacić za konto?",
             "Nie. Konto księgowej do podglądu faktur, kosztów i raportów jest bezpłatne."),
        ],
    ),
    dict(
        slug="funkcje/crm",
        menu="CRM i karta klienta",
        title="Prosty CRM dla małej firmy z fakturami · Sygnavo",
        desc="Karta klienta z całą historią: faktury, WZ, oferty, maile, notatki i pliki. Dane firmy po NIP "
             "z GUS, status VAT z białej listy i należności.",
        eyebrow="CRM",
        h1="CRM, w którym faktury są na karcie klienta",
        lead="Klikasz nazwę klienta w dowolnym miejscu programu i widzisz wszystko: ile winien, co mu "
             "wysłałeś, o czym rozmawialiście i co jest do zrobienia.",
        kolor="k3",
        sekcje=[
            ("Karta klienta", "Na górze dane i szybkie przyciski: faktura, WZ, oferta, e-mail. Niżej "
             "podsumowanie: do zapłaty, po terminie i sprzedaż razem.", [
                "Oś czasu: notatki, maile, SMS-y, rozmowy, faktury, oferty",
                "Notatki dla całego zespołu, z datą i autorem",
                "Osoby kontaktowe, pliki i historia zmian",
            ]),
            ("Dane bez przepisywania", "Wpisujesz NIP, a nazwa, adres, REGON i KRS pobierają się z GUS. Status "
             "VAT i konta bankowe sprawdzają się na białej liście.", []),
            ("Nic nie ucieka", "Filtr „skontaktować się dziś” pokazuje klientów, do których trzeba wrócić. "
             "Typ kontrahenta (klient, dostawca, partner) porządkuje listę.", []),
        ],
        pytania=[
            ("Czy mogę przenieść klientów z innego programu?",
             "Tak. Przenosimy klientów, produkty i faktury, np. z Firmao, Fakturowni albo wFirmy."),
            ("Czy CRM jest w darmowym planie?",
             "Dane firmy po NIP są w każdym planie, także w darmowym. Karta klienta z historią, mailami i plikami jest od planu Firma."),
        ],
    ),
    dict(
        slug="funkcje/magazyn",
        menu="Magazyn, WZ i PZ",
        title="Program magazynowy z WZ, PZ i czytnikiem kodów · Sygnavo",
        desc="Wydania WZ i przyjęcia PZ, stany produktów, jedna faktura z kilku WZ i czytnik kodów kreskowych "
             "w telefonie albo na USB.",
        eyebrow="Magazyn",
        h1="Magazyn z WZ, PZ i fakturą z kilku WZ",
        lead="Wydajesz towar dokumentem WZ, przyjmujesz dostawę na PZ, a stany zmieniają się same. Na koniec "
             "miesiąca z kilku WZ robisz jedną fakturę.",
        kolor="k7",
        sekcje=[
            ("WZ i PZ", "WZ zmniejsza stan produktów, PZ go zwiększa. Usługi, np. dojazd, stanu nie zmieniają.", [
                "Filtr „WZ bez faktury” pokazuje, czego jeszcze nie zafakturowano",
                "Kolumna Zapłata pokazuje, czy faktura do WZ jest opłacona",
                "Kod produktu widać w programie, a na dokumencie dla klienta tylko nazwę",
            ]),
            ("Jedna faktura z kilku WZ", "Zaznaczasz wydania jednego odbiorcy i klikasz Faktura z zaznaczonych "
             "WZ. Powstaje szkic z wszystkimi pozycjami i numerami WZ w uwagach.", []),
            ("Czytnik kodów", "Aparat w telefonie albo czytnik USB dodaje produkty do WZ i innych dokumentów.", []),
        ],
        pytania=[
            ("Czy mogę zrobić WZ z zamówienia?",
             "Tak. Z zamówienia od klienta robisz WZ, a z zamówienia do dostawcy PZ."),
            ("W którym planie jest magazyn?",
             "Magazyn, WZ i czytnik kodów są od planu Firma (89 zł za osobę miesięcznie). Wiele magazynów (w trakcie realizacji) będzie w planie Handel."),
        ],
    ),
    dict(
        slug="funkcje/oferty-zamowienia",
        menu="Oferty i zamówienia",
        title="Oferty PDF i zamówienia w jednym programie · Sygnavo",
        desc="Oferty w PDF z gotowych wzorów, zamówienie z oferty jednym kliknięciem, a z zamówienia faktura i WZ. "
             "Terminy i statusy na pulpicie.",
        eyebrow="Oferty i zamówienia",
        h1="Od oferty do faktury bez przepisywania",
        lead="Wysyłasz klientowi ładną ofertę w PDF. Gdy ją przyjmie, robisz z niej zamówienie, a potem fakturę "
             "i WZ. Pozycje przechodzą same.",
        kolor="k5",
        sekcje=[
            ("Oferty", "Oferty z gotowych wzorów, z pozycjami z bazy produktów. Status oferty widać na liście "
             "i na karcie klienta.", []),
            ("Zamówienia od klientów i do dostawców", "Każde zamówienie ma termin realizacji. Po terminie "
             "świeci na czerwono na liście, na karcie klienta i na pulpicie Start.", [
                "Zamówienie z oferty jednym kliknięciem",
                "Faktura i WZ z zamówienia",
                "Własne statusy zamówień",
            ]),
        ],
        pytania=[
            ("Czy zamówienia ze sklepu internetowego też tu trafią?",
             "Tak, w planie Handel zamówienia ze sklepu Shopify i z Allegro wpadają do tej samej listy."),
        ],
    ),
    dict(
        slug="przejscie-z-firmao",
        menu="Przejście z Firmao",
        title="Przejście z Firmao do Sygnavo: import danych · Sygnavo",
        desc="Przenosisz się z Firmao? Klientów, produkty, faktury, oferty i zamówienia przeniesiesz sam, za darmo, "
             "w kilka minut. Możemy też zrobić to za Ciebie.",
        eyebrow="Przejście z innego programu",
        h1="Przenosisz się z Firmao? Dane przeniesiesz w kilka minut",
        lead="Sygnavo powstało w firmie, która sama przeszła z Firmao. Dlatego import z Firmao znamy od podszewki.",
        kolor="k4",
        sekcje=[
            ("Co przenosimy", "Klientów i dostawców, produkty, faktury, oferty i zamówienia z numerami, statusami "
             "i pozycjami. Zamówienia zostają powiązane z ofertami.", []),
            ("Jak to wygląda", "Zakładasz firmę w Sygnavo i w Ustawieniach, w sekcji Przeniesienie danych, wpisujesz "
             "dostęp do API Firmao. Sygnavo samo przenosi dane, a Ty sprawdzasz je na spokojnie. W Firmao nic się "
             "nie zmienia, więc do dnia przejścia możesz dalej w nim pracować.", [
                "Samodzielne przeniesienie: za darmo, w każdym planie",
                "Przeniesiemy dane za Ciebie: gratis przy płatności rocznej, w innym wypadku od 299 zł jednorazowo",
                "Tak samo przeniesiesz dane z iFirma; z Fakturowni i wFirmy przeniesiemy je za Ciebie",
            ]),
        ],
        pytania=[
            ("Czy numeracja faktur zostanie zachowana?",
             "Tak. Faktury przechodzą z oryginalnymi numerami, a wzór numeracji ustawisz w Ustawieniach."),
        ],
    ),
]

for _p in PODSTRONY:
    _p.setdefault("grupa", "funkcje")
PODSTRONY[-1]["grupa"] = "przejscie"


def _s(slug, menu, title, desc, eyebrow, h1, lead, kolor, sekcje, pytania, grupa):
    return dict(slug=slug, menu=menu, title=title, desc=desc, eyebrow=eyebrow, h1=h1, lead=lead, kolor=kolor,
                sekcje=sekcje, pytania=pytania, grupa=grupa)


PODSTRONY += [
    _s("integracje/ksef", "KSeF", "Integracja z KSeF: wysyłka i pobieranie faktur · Sygnavo",
       "Sygnavo wysyła faktury sprzedaży do KSeF, pobiera faktury kosztowe i pokazuje numer KSeF, XML i UPO. "
       "Logowanie tokenem albo certyfikatem.",
       "Integracja", "KSeF w Sygnavo", "Połączenie z Krajowym Systemem e-Faktur jest w każdym planie, także "
       "w darmowym. Podłączasz je raz, w Ustawieniach firmy.", "k2",
       [("Co robi integracja", "Wysyła faktury sprzedaży do KSeF i co kilka godzin pobiera faktury kosztowe.", [
           "Numer KSeF, XML i UPO przy każdej fakturze",
           "Wysyłka kilku faktur naraz",
           "Środowisko testowe MF do bezpiecznej próby",
       ]),
        ("Jak podłączyć", "W Aplikacji Podatnika KSeF generujesz token albo certyfikat dla NIP firmy. W Sygnavo: "
         "Ustawienia, sekcja KSeF, wklejasz token albo wgrywasz certyfikat i zapisujesz.", [])],
       [("Czy integracja z KSeF kosztuje dodatkowo?", "Nie. KSeF jest w każdym planie, także w planie Start za 0 zł."),
        ("Gdzie jest instrukcja?", "W centrum pomocy, w artykule KSeF: podłączenie i wysyłka faktur.")], "integracje"),
    _s("integracje/gus-biala-lista", "GUS i biała lista VAT", "Dane firmy po NIP z GUS i biała lista VAT · Sygnavo",
       "Wpisujesz NIP, a nazwa, adres, REGON i KRS pobierają się z GUS. Status VAT i rachunki bankowe "
       "sprawdzają się na białej liście Ministerstwa Finansów.",
       "Integracja", "Dane firmy po NIP i biała lista VAT", "Nie przepisujesz danych z rejestrów. Sygnavo pobiera "
       "je samo i ostrzega, gdy konto do przelewu nie jest na białej liście.", "k4",
       [("GUS (REGON)", "Oficjalna nazwa i adres siedziby, REGON, KRS i forma prawna. Działa też dla firm, "
         "które nie są podatnikami VAT.", []),
        ("Biała lista VAT", "Status VAT kontrahenta i jego rachunki zgłoszone do urzędu, na karcie kontrahenta "
         "i przy każdej niezapłaconej fakturze kosztowej.", [
           "Odświeżanie raz w tygodniu albo od razu przyciskiem",
           "Ostrzeżenie, gdy konta z faktury nie ma w wykazie",
       ])],
       [("W którym planie jest sprawdzanie NIP?", "W każdym, także w darmowym planie Start.")], "integracje"),
    _s("integracje/shopify", "Shopify", "Integracja Shopify z fakturami i magazynem · Sygnavo",
       "Zamówienia ze sklepu Shopify same trafiają do Sygnavo co kilka minut. Z zamówienia robisz fakturę, "
       "WZ i nadajesz paczkę u kuriera.",
       "Integracja", "Shopify połączony z fakturami", "Zamówienia ze sklepu wpadają do jednej listy razem "
       "z zamówieniami z telefonu i maila. Produkty łączą się z magazynem po kodzie SKU.", "k1",
       [("Co przychodzi ze sklepu", "Pozycje, płatność (opłacone, nieopłacone, za pobraniem), sposób dostawy, "
         "paczkomat, adres i to, czy klient chce fakturę na firmę.", [
           "Bez dublowania zamówień przy kolejnych pobraniach",
           "Klient dopasowany do kontrahenta po NIP albo e-mailu",
           "Anulowane w sklepie przechodzi na „anulowane”",
       ]),
        ("Bezpiecznie", "Sygnavo tylko czyta sklep. Niczego w nim nie zmienia i nie pisze do Twoich klientów.", [])],
       [("W którym planie jest Shopify?", "W planach Handel i Biznes.")], "integracje"),
    _s("integracje/allegro", "Allegro", "Integracja Allegro z fakturami i magazynem · Sygnavo",
       "Opłacone zamówienia z Allegro same trafiają do Sygnavo. Oferty łączą się z produktami w magazynie, "
       "a z zamówienia wystawiasz fakturę i nadajesz paczkę.",
       "Integracja", "Allegro połączone z magazynem i fakturami", "Do Sygnavo trafiają zamówienia gotowe do "
       "realizacji, z ostatecznymi danymi kupującego i do faktury.", "k6",
       [("Oferty i produkty", "Oferty łączą się z produktami w magazynie, gdy sygnatura oferty jest równa kodowi "
         "produktu. Niepowiązane wybierasz z listy albo dodajesz do magazynu jednym przyciskiem.", []),
        ("Z zamówienia dalej", "Faktura z zamówienia, WZ i paczka u kuriera, bez przepisywania danych.", [])],
       [("W którym planie jest Allegro?", "W planach Handel i Biznes.")], "integracje"),
    _s("integracje/apaczka", "Kurierzy (Apaczka)", "Nadawanie paczek z zamówienia przez Apaczkę · Sygnavo",
       "Z zamówienia w Sygnavo sprawdzasz ceny kilku kurierów, zamawiasz odbiór i drukujesz etykietę. "
       "Numer przesyłki i status zostają w zamówieniu.",
       "Integracja", "Paczka nadana prosto z zamówienia", "Klikasz Nadaj paczkę, porównujesz ceny kurierów "
       "i zamawiasz. Etykieta PDF i numer przesyłki zostają przy zamówieniu.", "k3",
       [("Jak to działa", "Sygnavo łączy się z Twoim kontem w Apaczce. Płacisz Apaczce według jej cennika, "
         "z jej konta.", [
           "Ceny kilku kurierów w jednym oknie",
           "Status przesyłki odświeża się sam",
       ])],
       [("W którym planie są kurierzy?", "W planach Handel i Biznes.")], "integracje"),
    _s("integracje/poczta", "Poczta e-mail (Gmail, IMAP)", "Poczta firmowa w CRM: Gmail i IMAP · Sygnavo",
       "Podłącz skrzynkę firmy przez IMAP i SMTP, także Gmail. Wysyłaj faktury i oferty z adresu firmy, "
       "a maile od klientów zobaczysz na ich kartach.",
       "Integracja", "Poczta firmy w jednym miejscu z klientami", "Faktury i oferty wychodzą z adresu Twojej "
       "firmy, a odebrane maile lądują na karcie właściwego klienta.", "k5",
       [("Jakie skrzynki", "Każda skrzynka z IMAP i SMTP: Gmail (z hasłem aplikacji), Google Workspace, "
         "Microsoft, poczta u dostawcy hostingu.", []),
        ("Na karcie klienta", "Maile z załącznikami są na osi czasu kontrahenta, obok faktur i notatek.", []),
        ("Nadawca nie wie, że otworzyłeś mail", "Obrazki w mailach często służą do śledzenia: mówią nadawcy, że mail "
         "otwarto, kiedy i z jakiego urządzenia. Sygnavo domyślnie je ukrywa.", [
           "Obrazy z internetu pokazują się dopiero po kliknięciu „Pokaż obrazy”",
           "Piksele śledzące są usuwane zawsze, także po pokazaniu obrazów",
           "Zaufanych nadawców dodajesz przyciskiem „Zawsze pokazuj od…”, a listę zmieniasz w ustawieniach poczty",
           "Obrazy idą przez serwer Sygnavo, więc nadawca nie widzi Twojego adresu IP ani przeglądarki",
       ])],
       [("W którym planie?", "Własna skrzynka jest od planu Faktury, maile na karcie klienta od planu Firma."),
        ("Czy nadawca dowie się, że przeczytałem jego mail?", "Nie z obrazków w treści. Sygnavo ukrywa obrazy z "
         "internetu i usuwa piksele śledzące. Nadawca dowie się tylko wtedy, gdy sam odpiszesz albo potwierdzisz odbiór.")],
       "integracje"),
    _s("branze/autokomis", "Autokomis i handel autami", "Program dla autokomisu: auta, faktury, klienci · Sygnavo",
       "Program dla komisu i handlu samochodami: ewidencja aut z VIN i ceną zakupu, faktura VAT "
       "marża z karty auta, klienci, KSeF i koszty w jednym miejscu.",
       "Branża", "Program dla autokomisu", "Sygnavo powstało w firmie, która handluje autami. Każde auto ma "
       "kartę, a fakturę sprzedaży wystawiasz prosto z niej.", "k6",
       [("Auta na placu", "Marka, model, VIN, rok, przebieg, rejestracja, data i cena zakupu, dokument zakupu "
         "i cena sprzedaży. Status: na placu, zarezerwowany, sprzedany.", []),
        ("Sprzedaż i faktura marża", "Przycisk Wystaw fakturę na karcie auta. Przy aucie używanym wybierasz "
         "fakturę VAT marża: cena nabycia przychodzi z karty auta, a VAT od marży program liczy sam. "
         "Faktura trafia do KSeF i na kartę klienta.", [
           "Koszty napraw i części z KSeF w jednym folderze",
           "Historia klienta: oferty, maile, rozmowy",
       ])],
       [("Czy ewidencja aut jest w każdym planie?", "Napisz do nas, a włączymy moduł aut dla Twojej firmy.")],
       "branze"),
    _s("branze/sklep-internetowy", "Sklep internetowy", "Program dla sklepu internetowego z Shopify i Allegro · Sygnavo",
       "Zamówienia z Shopify i Allegro, magazyn, faktury z KSeF i nadawanie paczek w jednym programie "
       "dla sklepu internetowego.",
       "Branża", "Jeden program dla sklepu internetowego", "Zamówienia ze sklepu i z Allegro, stany magazynu, "
       "faktury i paczki. Bez przeklejania między pięcioma oknami.", "k1",
       [("Cały dzień sklepu", "Rano widzisz nowe zamówienia na pulpicie Start, z zamówienia robisz fakturę "
         "i WZ, a paczkę nadajesz u kuriera jednym kliknięciem.", []),
        ("Magazyn", "Produkty łączą się z ofertami po kodzie. Czytnik kodów w telefonie przyspiesza pakowanie.", [])],
       [("Który plan wybrać?", "Plan Handel: Shopify, Allegro i kurierzy. Wiele magazynów jest w trakcie realizacji.")], "branze"),
    _s("branze/hurtownia", "Hurtownia i dystrybucja", "Program dla hurtowni: WZ, faktura z kilku WZ, KSeF · Sygnavo",
       "Wydania WZ, faktura zbiorcza z kilku WZ, zamówienia z terminem, czytnik kodów i należności klientów "
       "w jednym programie dla hurtowni.",
       "Branża", "Program dla hurtowni", "Wydajesz towar na WZ przez cały miesiąc, a na koniec robisz jedną "
       "fakturę z kilku WZ dla każdego odbiorcy.", "k7",
       [("WZ i faktura zbiorcza", "Filtr „WZ bez faktury” pokazuje, czego jeszcze nie zafakturowano. "
         "Kolumna Zapłata pokazuje, kto zapłacił.", []),
        ("Należności", "Na karcie klienta widać, ile winien i co jest po terminie. Przypomnienie o płatności "
         "wysyłasz z faktury.", [])],
       [("Który plan wybrać?", "Plan Firma: magazyn, WZ, czytnik kodów i karta klienta.")], "branze"),
    _s("branze/uslugi", "Firma usługowa", "Program dla firmy usługowej: umowy i faktury cykliczne",
       "Umowy z klientami, faktury cykliczne, oferty, zadania i sprzęt u klienta w jednym programie dla "
       "firmy usługowej i serwisu.",
       "Branża", "Program dla firmy usługowej", "Umowa z klientem sama wystawia faktury co miesiąc, a na "
       "karcie klienta masz sprzęt, zadania i całą korespondencję.", "k3",
       [("Umowy i faktury cykliczne", "Status umowy, skan podpisanej umowy i aneksów, faktura co miesiąc "
         "bez Twojego udziału.", []),
        ("Oferty i zadania", "Oferta w PDF z gotowego wzoru, zadania i kalendarz dla zespołu.", [])],
       [("Który plan wybrać?", "Plan Firma: umowy, oferty, zadania, kalendarz i sprzęt.")], "branze"),
]

# SEO 5.12.2026: strona pod frazy „darmowy program do faktur” (Ubersuggest PL: 1900/mies., z KSeF 1000/mies.).
# Fakty z app/features.py: plan Start 0 zl, 1 osoba, limit 5 faktur w miesiacu (PLAN_INVOICES), 1 GB, koszty z KSeF.
PODSTRONY += [
    _s("darmowy-program-do-faktur", "Darmowy program do faktur",
       "Darmowy program do faktur online, bez karty · Sygnavo",
       "Plan Start za 0 zł na zawsze: do 5 faktur w miesiącu, wysyłka do KSeF, faktury kosztowe, dane klienta "
       "po NIP. Bez karty i bez okresu próbnego, który się kończy.",
       "Plan Start za 0 zł", "Darmowy program do faktur",
       "Wystawiasz faktury w przeglądarce, na komputerze albo w telefonie. Plan Start kosztuje 0 zł na zawsze, "
       "a gdy firma urośnie, przechodzisz na wyższy plan i nic nie tracisz.", "k2",
       [("Co jest w planie Start za 0 zł", "Plan dla jednej osoby i małej działalności. Nie podajesz karty, "
         "nie instalujesz programu i nie ma okresu próbnego, który się kończy.", [
           "Do 5 faktur w miesiącu",
           "Wysyłka faktur do KSeF i faktury kosztowe pobierane z KSeF",
           "Dane nabywcy uzupełniane po NIP z GUS i białej listy VAT",
           "Lista produktów i kontrahentów",
           "1 GB miejsca na dane",
       ]),
        ("Kiedy warto przejść na płatny plan", "Gdy wystawiasz więcej niż 5 faktur w miesiącu albo potrzebujesz "
         "czegoś więcej niż samych faktur. Każdy płatny plan sprawdzisz najpierw przez 14 dni za darmo, bez karty.", [
           "Faktury (24 zł netto za osobę miesięcznie): faktury bez limitu, faktura VAT marża, płatności online BLIK, "
           "przypomnienia o płatności i raport dla księgowej",
           "Firma (89 zł netto za osobę miesięcznie): do tego klienci, oferty, zamówienia, magazyn i faktury cykliczne",
           "Jeśli po 14 dniach nie wybierzesz płatnego planu, firma przechodzi na Start za 0 zł, a dane zostają",
       ]),
        ("Online, bez instalowania", "Sygnavo działa w przeglądarce. Dane są na serwerze z kopią zapasową, więc "
         "fakturę wystawisz z komputera w biurze i z telefonu w drodze.", [])],
       [("Czy plan Start jest naprawdę darmowy?",
         "Tak. Jedna osoba może wystawić do 5 faktur w miesiącu, z KSeF, bez opłat i bez karty."),
        ("Co się stanie, gdy wystawię więcej niż 5 faktur w miesiącu?",
         "Program pokaże, że miesięczny limit jest wykorzystany, i podpowie zmianę planu. Wystawione faktury "
         "i dane zostają bez zmian. Proformy nie liczą się do limitu."),
        ("Czy muszę podać kartę przy rejestracji?",
         "Nie. Ani w planie Start, ani w 14-dniowym okresie próbnym płatnych planów.")],
       "funkcje"),
]
