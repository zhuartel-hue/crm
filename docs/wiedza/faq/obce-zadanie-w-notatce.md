# Dlaczego w notatce kontrahenta jest zadanie innego klienta?

**Pytanie (właściciel, 4.12.2026):** „mam notatkę, a w niej jest zadanie innego kontrahenta, o co chodzi?”

**Odpowiedź:** to pozostałość po przeniesieniu notatek z Firmao. Firmao samo podpinało nową notatkę pod ostatnie
zadanie, nad którym pracowałeś, także gdy to zadanie dotyczyło zupełnie innego klienta. Przy przenoszeniu Sygnavo
dopisywało nazwę tego zadania na końcu notatki („Zadanie: …”), więc na karcie wyglądało to tak, jakby notatka
była o kimś innym. Treść samej notatki jest poprawna i leży u właściwego kontrahenta, błędna była tylko ta
ostatnia linia.

Teraz Sygnavo dopisuje linię „Zadanie: …” tylko wtedy, gdy zadanie należy do tego samego kontrahenta co notatka.
Obce linie w notatkach przeniesionych wcześniej usuwa jednorazowa naprawa (część importu
`obce_zadania_w_notatkach`); notatek wpisanych w Sygnavo ręcznie naprawa nie rusza.
