# ZeroMount Guard6.13 mit BRENE 0.0.79

Dieses Paket aktualisiert ZeroMount für SukiSU Nova @NOVA@, SuSFS 2.4.0 und @FIRMWARE@ von BRENE 0.0.77 auf 0.0.79. Modul-ID, Konfigurationsordner, gespeicherte Werte, Listen und die 3D-Oberfläche bleiben erhalten.

Neu unter **SUSFS & BRENE → BRENE**:

- **ADB-Socket verbergen** registriert `/dev/socket/adbd` als SuSFS-Pfad. Die Regel greift auch, wenn USB-Debugging erst später eingeschaltet wird.
- **BreZygisk Unmount** setzt oder entfernt die Datei `/data/adb/brezygisk/unmount`. Der Schalter wirkt nur mit dem separaten Modul BreZygisk und erst nach einem Neustart.
- **Verified-Boot-Hash** setzt `ro.boot.vbmeta.digest` früh beim Start auf einen selbst gespeicherten Wert.
- **KernelSU-Verzeichnisse verbergen** kennt zusätzlich `com.resukisu.resukisu.dev`.
- **Vector-Dateisichten verbergen** erfasst alle Dateien im Zygisk-Ordner von Vector.
- Regeln für den Benutzerspeicher warten im Hintergrund auf die erste Entsperrung. Alle anderen gelten sofort nach dem Start.
- Die Umleitungen für Hosts, libstagefright und LineageOS-Dateien übernehmen das SELinux-Label jetzt mit den Mitteln von Androids eigenem `chcon`. Bisher brach dieser Schritt dort ab und mit ihm alle folgenden BRENE-Regeln.
- Die Modulliste von BRENE 0.0.79 steht auf der BRENE-Seite.

Die neuen Schalter starten ausgeschaltet, der Boot-Hash ist leer. BRENE 0.0.79 selbst schaltet den ADB-Socket und den Filter für alle App-UIDs ab 10000 bei einer Neuinstallation ein; hier bleibt beides eine bewusste Auswahl. Die Option für Drittanbieter-UIDs hat BRENE entfernt. ZeroMount behält sie, damit eine gespeicherte Auswahl weiter gilt.

Der Adapter verlangt weiterhin genau SuSFS 2.4.0. Die eigenständigen BRENE-Startskripte werden nicht geladen. Die Installation und der Boot auf Android wurden nicht geprüft.
