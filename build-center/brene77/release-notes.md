# ZeroMount Guard6.13 mit BRENE 0.0.77

Dieses Paket aktualisiert das mitgelieferte ZeroMount für SukiSU Nova 35095, SuSFS 2.4.0 und S928BXXU6EZJB. Es verwendet dieselbe Modul-ID und den vorhandenen Konfigurationsordner. Die native ARM64-Komponente und die 3D-Hauptoberfläche stammen aus dem Ausgangspaket.

Unter **SUSFS & BRENE → BRENE** stehen die Ausnahmelisten für TMP und SD-Karte, die GApps-Option und die Liste für App-Ordner bereit. Die neuen Schalter starten ausgeschaltet und die neuen Listen leer. Änderungen werden nach dem nächsten Boot bei aktiven ZeroMount-Freigaben angewendet. Für die Ausnahmelisten muss der jeweilige Standardfilter in ZeroMount Settings ausgeschaltet sein. Die GApps-Option benötigt Path Hiding und Maps Hiding.

Die automatische Ordnerlöschung des eigenständigen BRENE-Moduls wurde durch SuSFS-Pfadregeln für ausgewählte Paketnamen ersetzt. Die Regeln ändern die Sichtbarkeit. Die Dateien in den App-Ordnern bleiben erhalten. Der Adapter lädt die eigenständigen BRENE-Installationsskripte und die eigenständige WebUI nicht.

Die Paketdateien und ihre Prüfsummen wurden lokal abgeglichen. Die Installation und der Boot auf Android wurden nicht geprüft.
