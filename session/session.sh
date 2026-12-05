#!/bin/sh
# Sessao TempleOS (o que o LightDM vai chamar).
# Roda num barramento D-Bus proprio. O dbus-daemon guarda o ambiente de quando
# sobe, entao o xfconfd ativado por esse barramento le $CFG/xfconf-home e o xfwm4 daqui tem
# tema e opcoes proprios -- o canal xfwm4 da sessao XFCE nao e tocado. Os apps
# voltam ao XDG_CONFIG_HOME normal logo depois.
D=$(cd "$(dirname "$0")" && pwd)

if [ -z "$TEMPLEOS_SESSAO" ]; then
  CFG=${XDG_CONFIG_HOME:-$HOME/.config}/templeos
  export TEMPLEOS_SESSAO=1 TEMPLEOS_CFG="$CFG" TEMPLEOS_XCH="${XDG_CONFIG_HOME-}"
  exec env XDG_CONFIG_HOME="$CFG/xfconf-home" dbus-run-session -- sh "$0" "$@"
fi
if [ -n "$TEMPLEOS_XCH" ]; then export XDG_CONFIG_HOME="$TEMPLEOS_XCH"; else unset XDG_CONFIG_HOME; fi
unset TEMPLEOS_XCH
CFG=$TEMPLEOS_CFG
export TEMPLEOS_WM_PID=$$  # a ultima linha faz exec no xfwm4: o PID continua este

export XDG_CURRENT_DESKTOP=TempleOS
export TEMPLEOS_TERM="kitty --config '$CFG/kitty.conf'"

# Ajustes locais (teclado, ultima tecla, menu): ver config/sessao.conf.
[ -f "$CFG/sessao.conf" ] && . "$CFG/sessao.conf"
export TEMPLEOS_TECLA TEMPLEOS_MENU_INICIAL TEMPLEOS_RESERVA_BLOQUEIO TEMPLEOS_BLOQUEIO_MIN \
  TEMPLEOS_ESCONDE TEMPLEOS_BIPE TEMPLEOS_BANDEJA TEMPLEOS_BANDEJA_CORES TEMPLEOS_ESCALA \
  TEMPLEOS_AC_CTRL_F

# Teclado: no XFCE quem aplica o layout e o xfsettingsd, que aqui nao roda.
# Precisa vir antes do atalhos.py, que traduz as teclas pelo mapa atual.
if [ -n "$XKB_LAYOUT" ]; then
  setxkbmap ${XKB_MODEL:+-model "$XKB_MODEL"} -layout "$XKB_LAYOUT" \
    -option '' ${XKB_OPTIONS:+-option "$XKB_OPTIONS"}  # '' limpa as anteriores
fi

# Tela sempre acesa, como no original. Aqui nao roda gerenciador de energia e
# valeria o padrao do Xorg, que apaga o monitor apos 10 min parado.
if [ "$TEMPLEOS_TELA_ACESA" != 0 ]; then
  xset s off s noblank -dpms
fi

# Resolucao: o X sobe na nativa do monitor. Com TEMPLEOS_RESOLUCAO a sessao ja
# nasce na escolhida, em vez de trocar com tudo aberto. Na saida marcada como
# primaria, ou na primeira conectada.
if [ -n "$TEMPLEOS_RESOLUCAO" ] && command -v xrandr >/dev/null; then
  saida=$(xrandr --query | awk '/ connected primary/ {print $1; exit}')
  [ -n "$saida" ] || saida=$(xrandr --query | awk '/ connected/ {print $1; exit}')
  [ -n "$saida" ] && xrandr --output "$saida" --mode "$TEMPLEOS_RESOLUCAO"
fi

# Tela de boot (boot.py): o texto do kernel do original ate o fundo aparecer.
# Logo no comeco, para cobrir o resto subindo.
[ "$TEMPLEOS_BOOT" != 0 ] && python3 "$D/boot.py" &

# Tema (paleta.py e fontes.py): se o tema.json pede outra paleta, fonte ou
# escala que a aplicada, gera os temas de novo antes do xfwm4 e do terminal
# subirem (e antes da escala, que le a aplicada). Igual, nao faz nada.
python3 "$D/paleta.py" aplica --login

# Escala (ver escala.py): o maior multiplo de 640x480 que cabe na tela, 2x em
# 1280x1024. Da o tema do xfwm4, o tamanho do cursor e a copia do
# xsettingsd.conf com ele. O fundo.py acerta o resto e segue as trocas.
TEMPLEOS_E=2 TEMPLEOS_TEMA=TempleOS XCURSOR_SIZE=22 TEMPLEOS_XSETTINGSD="$D/config/xsettingsd.conf"
eval "$(python3 "$D/escala.py" --sh 2>/dev/null)"
export XCURSOR_THEME=TempleOS XCURSOR_SIZE
# 96 DPI fixo: a fonte e de pixels e so sai exata em multiplos de 8px (6pt)
printf 'Xft.dpi: 96\nXcursor.theme: TempleOS\nXcursor.size: %d\n' "$XCURSOR_SIZE" | xrdb -merge 2>/dev/null
# ...isso vale para Xcursor (kitty, xfwm4, Qt); os apps GTK pedem o cursor ao
# XSETTINGS, e o fundo.py poe o da raiz (a tela atras de tudo)
command -v xsettingsd >/dev/null && xsettingsd -c "$TEMPLEOS_XSETTINGSD" &

# Agente de senha do polkit: sem um, montar disco no Thunar e ligar a camera
# virtual do OBS falham sem perguntar nada. Fala com o barramento do sistema,
# entao o D-Bus proprio da sessao nao atrapalha. O caminho muda por distro.
for a in /usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1 \
         /usr/libexec/polkit-gnome-authentication-agent-1 \
         /usr/lib/x86_64-linux-gnu/polkit-gnome/polkit-gnome-authentication-agent-1; do
  [ -x "$a" ] && { "$a" & break; }
done

# O systemd --user so esta no barramento do usuario; a ponte o poe tambem no
# da sessao (systemd-run --user --wait, scopes do flatpak). Antes dos apps.
python3 "$D/ponte-systemd.py" &

# Notificacoes no estilo da sessao. Antes de qualquer app, senao o D-Bus ativa o
# notifyd instalado na primeira notificacao.
python3 "$D/avisos.py" &

# org.freedesktop.ScreenSaver: os pedidos de "nao apague a tela" dos players e
# o bloqueio por inatividade (TEMPLEOS_BLOQUEIO_MIN). Depois do xset acima, que
# ele guarda e devolve ao sair, e antes dos apps, que perguntam por ele uma vez.
python3 "$D/protetor.py" &

# Thunar ja como daemon: toda janela dele (Windows+E, menu, "abrir pasta"
# pedido por outro app via D-Bus) sai deste processo, que tem o tema TempleOS.
command -v thunar >/dev/null && sh "$D/thunar.sh" --daemon &

# AutoComplete do terminal (autocomplete.py e .zsh). Ctrl+F1..F10 sao dele, como
# no original; ele mesmo tira esses atalhos do xfwm4 da sessao.
python3 "$D/autocomplete.py" &

GTK_THEME=$TEMPLEOS_TEMA python3 "$D/fundo.py" &
# atalhos, PersonalMenu, Deus e o arranjo do boot (menu + primeiro terminal,
# calculados pela resolucao da tela)
GTK_THEME=$TEMPLEOS_TEMA python3 "$D/atalhos.py" &
GTK_THEME=$TEMPLEOS_TEMA exec xfwm4 --replace
