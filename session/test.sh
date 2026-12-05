#!/bin/sh
# Sessao TempleOS de teste em Xephyr :9, com HOME falso: nada da sessao real
# e tocado. O zsh e o oh-my-zsh entram por symlink; o resto vem do instalar.sh.
# Precisa do Xephyr (xorg-server-xephyr).
# Uso: sh testar.sh [diretorio-de-teste]
D=$(cd "$(dirname "$0")" && pwd)
T=${1:-${XDG_RUNTIME_DIR:-/tmp}/templeos-teste}
F="$T/home"
rm -rf "$T"
mkdir -p "$F/.config" "$F/.local/share/fonts" "$F/.local/share/icons"
# Shell e icones de verdade entram por symlink, para o terminal do teste
# parecer o de sempre.
for p in .zshrc .oh-my-zsh .icons; do
  [ -e "$HOME/$p" ] && ln -s "$HOME/$p" "$F/$p"
done
# Pastas em que o instalar.sh escreve nunca entram inteiras por symlink (senao
# o instalar.sh grava no HOME real): so o conteudo, e sem o que a sessao instala.
ln -s "$HOME/.local/share/fonts" "$F/.local/share/fonts/pessoais"
for p in "$HOME"/.local/share/icons/*; do
  case ${p##*/} in TempleOS|TempleOS-Thunar) ;; *) ln -s "$p" "$F/.local/share/icons/" ;; esac
done
# TEMPLEOS_PALETA_TESTE=ambar (ou outra de dados/paletas.json): o teste nasce nela
# TEMPLEOS_FUNDO_TESTE="/caminho/img.png traco": e com esse papel de parede
if [ -n "$TEMPLEOS_PALETA_TESTE$TEMPLEOS_FUNDO_TESTE" ]; then
  mkdir -p "$F/.config/templeos"
  printf '{"paleta": "%s"}\n' "${TEMPLEOS_PALETA_TESTE:-vga}" > "$F/.config/templeos/tema.json"
fi
if [ -n "$TEMPLEOS_FUNDO_TESTE" ]; then
  # shellcheck disable=SC2086
  TEMPLEOS_CFG="$F/.config/templeos" python3 "$D/papel.py" $TEMPLEOS_FUNDO_TESTE
fi
sh "$D/instalar.sh" "$F" > "$T/instalar.log" 2>&1
# wpctl falso: as teclas de volume e o Ctrl+Alt+M do teste nao mexem no som de
# verdade (o PipeWire e um so para as duas sessoes). Anota em $T/wpctl.log.
mkdir -p "$T/bin"
printf '#!/bin/sh\necho "$*" >> "%s/wpctl.log"\n[ "$1" = get-volume ] && echo "Volume: 0.50"\nexit 0\n' \
  "$T" > "$T/bin/wpctl"
chmod +x "$T/bin/wpctl"

# TEMPLEOS_TELA muda a resolucao do teste (padrao: 1280x1024)
Xephyr :9 -screen "${TEMPLEOS_TELA:-1280x1024}" -resizeable -no-host-grab >/dev/null 2>&1 &
sleep 1.5
# A reserva do bloqueio nao pode ser o dm-tool: ele bloquearia a sessao de verdade.
# E os avisos do teste ficam fora do barramento do usuario, que e o da sessao real.
env -u XDG_CONFIG_HOME -u XDG_STATE_HOME -u XDG_DATA_HOME -u SESSION_MANAGER \
    -u DBUS_SESSION_BUS_ADDRESS -u TEMPLEOS_SESSAO -u XDG_SEAT_PATH -u XDG_SESSION_PATH \
    TEMPLEOS_RESERVA_BLOQUEIO="touch '$T/reserva-acionada'" \
    TEMPLEOS_BARRAMENTO_USUARIO=0 \
    PATH="$T/bin:$PATH" HOME="$F" DISPLAY=:9 sh "$D/sessao.sh" >"$T/sessao.log" 2>&1 &
echo "teste em :9, home falso em $F"
