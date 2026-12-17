# Automatyzacja stanowiska pomiarowego modułów fotowoltaicznych

Skrypt umożliwiający generowanie charakterystyk modułów fotowoltaicznych, wraz z pomiarem temperatury na bierząco, trybem MPPT z algorytmem P&O i eksportem wyników w postaci raportu PDF. Kompatybilny ze sztucznym obciążeniem Array 3711A i podobnymi modelami. 

Stowrzony na potrzeby koła naukowego AGH Solar Plane w celu badania wydajności modułów fotowoltaicznych montowanych na skrzydłach samolotów solarnych.

Skryp bierze pod uwagę zakłucenia wynikającę z badania panalu fotowlotaicznego naświetlanego halogenem zasilanym prądem zmiennym, za pomocą Array 3771A


## Instalacja sterowników

Po podłączeniu interfejsu obciążenia w menedżerze urządzeń wyświetli się "PL2303HXA PHASED OUT SINCE 2012. PLEASE CONTACT YOUR SUPPLIER".
Należy wyłączyć wymuszanie podpisu sterownika (Disable driver signature enforcment), usunąć sterowniki tego urządzenia i ręcznie zainstalować sterowniki z katalogu Drivers.
Jeśli po instalacji interfejs nie jest wykrywany to trzeba go odłączyć i podłączyć na nowo do komputera.
Wtedy powinien zostać prawidłowo wykryty, a obok jego nazwy powinien pojawić się numer portu COM.

## Połączenie z raspberką

Należy połączyć się do labowej raspberki po kablu usb-c i ethernetowym i po chwili puścić skrypt kotek.bat, hasło do raspberki to kotek

