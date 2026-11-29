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
        desc="Wystawiaj faktury VAT, proformy, zaliczkowe i korekty, wysyłaj je do KSeF jednym kliknięciem. "
             "Faktury cykliczne, przypomnienia o płatności, raport dla księgowej. Start za 0 zł.",
        eyebrow="Faktury i KSeF",
        h1="Program do faktur z KSeF",
        lead="Wystawiasz fakturę w minutę, wysyłasz ją do KSeF jednym kliknięciem i od razu widzisz ją "
             "na karcie klienta i w raporcie dla księgowej.",
        kolor="k1",
        sekcje=[
            ("Wszystkie rodzaje faktur", "Faktura VAT, proforma i zaliczkowa. Korektę i fakturę końcową robisz "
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
            ("Mniej pracy co miesiąc", "Faktury za abonament, najem czy serwis wystawiają się same. Klient "
             "dostaje przypomnienie, gdy minie termin płatności.", [
                "Faktury cykliczne i umowy z automatyczną fakturą",
                "Jedna faktura z kilku dokumentów WZ",
                "Raport sprzedaży dla księgowej w PDF i CSV",
            ]),
        ],
        pytania=[
            ("Czy mogę wystawiać faktury do KSeF w darmowym planie?",
             "Tak. Plan Start za 0 zł obejmuje jedną osobę i do 10 faktur w miesiącu, razem z wysyłką do KSeF."),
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
        desc="Faktury zakupowe same pobierają się z KSeF. Sprawdzasz je w folderze Do weryfikacji, dodajesz "
             "skan, zaznaczasz zapłatę, a konto sprzedawcy sprawdza się na białej liście VAT.",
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
        desc="Karta klienta z całą historią: faktury, WZ, oferty, maile, rozmowy, notatki i pliki. Dane firmy "
             "po NIP z GUS, status VAT z białej listy, należności i przypomnienia o kontakcie.",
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
             "w telefonie albo na USB. Magazyn połączony z fakturami i zamówieniami.",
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
             "Magazyn, WZ i czytnik kodów są od planu Firma (79 zł za osobę miesięcznie). Wiele magazynów jest w planie Handel."),
        ],
    ),
    dict(
        slug="funkcje/oferty-zamowienia",
        menu="Oferty i zamówienia",
        title="Oferty PDF i zamówienia w jednym programie · Sygnavo",
        desc="Oferty w PDF z gotowych wzorów, zamówienie z oferty jednym kliknięciem, a z zamówienia faktura i WZ. "
             "Zamówienia z terminem realizacji, statusami i przypomnieniem na pulpicie.",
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
        desc="Przenosisz się z Firmao? Przeniesiemy klientów, produkty, faktury, oferty i zamówienia. "
             "Przy płatności rocznej import jest gratis.",
        eyebrow="Przejście z innego programu",
        h1="Przenosisz się z Firmao? Przeniesiemy dane za Ciebie",
        lead="Sygnavo powstało w firmie, która sama przeszła z Firmao. Dlatego import z Firmao znamy od podszewki.",
        kolor="k4",
        sekcje=[
            ("Co przenosimy", "Klientów i dostawców, produkty, faktury, oferty i zamówienia z numerami, statusami "
             "i pozycjami. Zamówienia zostają powiązane z ofertami.", []),
            ("Jak to wygląda", "Zakładasz firmę w Sygnavo, my przenosimy dane, a Ty sprawdzasz je na spokojnie. "
             "Do dnia przejścia możesz dalej pracować w starym programie.", [
                "Import gratis przy płatności rocznej, w innym wypadku od 299 zł jednorazowo",
                "Przenosimy też dane z Fakturowni i wFirmy",
            ]),
        ],
        pytania=[
            ("Czy numeracja faktur zostanie zachowana?",
             "Tak. Faktury przechodzą z oryginalnymi numerami, a wzór numeracji ustawisz w Ustawieniach."),
        ],
    ),
]
