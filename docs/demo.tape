# Roteiro de demonstração (VHS)
# Gere com: vhs docs/demo.tape
# Requer: https://github.com/charmbracelet/vhs, ffmpeg e uma fonte mono.
# Dica: rode com o comando `termpedia` no PATH e dados/cache já aquecidos
# (artigos gato/cat visitados uma vez) para as cenas terminarem nas pausas.
# As cenas acontecem dentro do menu interativo; no fim, saímos para a
# cena da pixel art braille direto do shell.

Output docs/demo.gif

Set FontSize 16
Set Width 1100
Set Height 720
Set Padding 24
Set FontFamily "Noto Sans Mono"
Set Theme "Catppuccin Mocha"
Set TypingSpeed 55ms

Type "termpedia --version"
Enter
Sleep 900ms

Type "termpedia"
Enter
Sleep 1800ms

Type "gato"
Enter
Sleep 3500ms

Type "l"
Enter
Sleep 2500ms

Type "q"
Enter
Sleep 900ms

Enter
Sleep 900ms

Type "buscar gat"
Enter
Sleep 2500ms

Enter
Sleep 3000ms

Enter
Sleep 900ms

Type "en:cat"
Enter
Sleep 3500ms

Enter
Sleep 900ms

Type "config tema neon"
Enter
Sleep 900ms

Type "q"
Enter
Sleep 900ms

Type "termpedia --render braille gato"
Enter
Sleep 3500ms
