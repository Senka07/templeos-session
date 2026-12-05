# AutoComplete do TempleOS no zsh da sessao (o servico e o autocomplete.py).
#
# A cada redesenho da linha, se a palavra antes do cursor mudou, pergunta ao
# servico pelo socket e guarda as sugestoes:
#   Ctrl+F1..F10       troca a palavra pela sugestao F01..F10 (historico e pasta)
#   Ctrl+0..9          troca pela palavra 0..9 do dicionario
#   Ctrl+Shift+0..9    mostra a definicao dela
#   Ctrl+Shift+F1..F10 abre no leitor o "codigo-fonte" da sugestao F01..F10
# Ctrl+0..9, Ctrl+Shift+0..9 e Ctrl+Shift+F1..F10 chegam pelas sequencias que
# o kitty.conf da sessao manda (o terminal normal nao distingue Ctrl+1 de 1, e
# Ctrl+Shift+F1..F10 sao atalhos do proprio kitty).

zmodload zsh/net/socket 2>/dev/null || return 0
autoload -Uz add-zle-hook-widget add-zsh-hook

typeset -g _ac_fd= _ac_palavra=$'\0'
typeset -ga _ac_locais _ac_dic
typeset -g _ac_sock=${XDG_RUNTIME_DIR:-/tmp}/templeos-ac-$UID-${DISPLAY//[^[:alnum:]]/}.sock

_ac_fecha() { [[ -n $_ac_fd ]] && exec {_ac_fd}>&-; _ac_fd= }

# Uma linha para o servico, a resposta em REPLY. Sem servico, ou se ele
# demorar, desiste calado (e fecha: uma resposta atrasada desalinharia as outras).
_ac_pede() {
  if [[ -z $_ac_fd ]]; then
    [[ -S $_ac_sock ]] || return 1
    zsocket $_ac_sock 2>/dev/null || return 1
    _ac_fd=$REPLY
  fi
  print -r -u $_ac_fd -- "$1" 2>/dev/null || { _ac_fecha; return 1 }
  read -r -t 0.3 -u $_ac_fd REPLY || { _ac_fecha; return 1 }
}

_ac_atualiza() {
  local w=
  [[ $LBUFFER =~ '[A-Za-z0-9_][A-Za-z0-9_.-]*$' ]] && w=$MATCH
  [[ $w == $_ac_palavra ]] && return
  _ac_palavra=$w
  if _ac_pede $'Q\t'"${WINDOWID:-0}"$'\t'"$PWD"$'\t'"${HISTFILE:-}"$'\t'"$w"; then
    _ac_locais=( "${(@ps:\x1f:)${REPLY%%$'\x1e'*}}" )
    _ac_dic=( "${(@ps:\x1f:)${REPLY#*$'\x1e'}}" )
  else
    _ac_locais=() _ac_dic=()
  fi
}

_ac_fim() {
  _ac_palavra=$'\0'
  _ac_pede $'E\t'"${WINDOWID:-0}"
}

# Troca a palavra antes do cursor pela escolhida
_ac_troca() {
  [[ -n $1 ]] || return 0
  LBUFFER=${LBUFFER[1,$(( ${#LBUFFER} - ${#_ac_palavra} ))]}$1
}

# No original Ctrl+Shift+F1..F10 pulam para onde a palavra e definida no
# codigo. Num shell: arquivo da pasta, ele mesmo; comando que e um script, o
# script; senao, a man page. O leitor e aberto pelo servico.
_ac_fonte() {
  local w=$1 p=
  [[ -n $w ]] || return 0
  if [[ -f $w ]]; then
    _ac_pede $'L\t'"LF:${w:a}"
  elif p=$(whence -p -- $w 2>/dev/null) && [[ $(head -c2 -- $p 2>/dev/null) == '#!' ]]; then
    _ac_pede $'L\t'"LF:$p"
  else
    _ac_pede $'L\t'"MP:$w"
  fi
}

() {
  local i
  local -a fs=( '\e[1;5P' '\e[1;5Q' '\e[1;5R' '\e[1;5S' '\e[15;5~' '\e[17;5~'
                '\e[18;5~' '\e[19;5~' '\e[20;5~' '\e[21;5~' )
  for i in {1..10}; do
    functions[_ac_f$i]="_ac_troca \"\${_ac_locais[$i]}\""
    zle -N _ac_f$i
    bindkey -M emacs $fs[i] _ac_f$i
    bindkey -M viins $fs[i] _ac_f$i
  done
  for i in {1..10}; do
    functions[_ac_src$i]="_ac_fonte \"\${_ac_locais[$i]}\""
    zle -N _ac_src$i
    bindkey -M emacs "\e[92$((i - 1))~" _ac_src$i
    bindkey -M viins "\e[92$((i - 1))~" _ac_src$i
  done
  for i in {0..9}; do
    functions[_ac_d$i]="_ac_troca \"\${_ac_dic[$((i + 1))]}\""
    functions[_ac_def$i]="[[ -n \${_ac_dic[$((i + 1))]} ]] && _ac_pede \$'D\\t'\"\${_ac_dic[$((i + 1))]}\""
    zle -N _ac_d$i
    zle -N _ac_def$i
    bindkey -M emacs "\e[90${i}~" _ac_d$i
    bindkey -M viins "\e[90${i}~" _ac_d$i
    bindkey -M emacs "\e[91${i}~" _ac_def$i
    bindkey -M viins "\e[91${i}~" _ac_def$i
  done
}

add-zle-hook-widget line-pre-redraw _ac_atualiza
# Esconder a janela ao rodar o comando: no preexec, nao com
# add-zle-hook-widget line-finish. Com o zsh-autosuggestions carregado, esse
# gancho dava "maximum nested function level reached" a cada Enter.
add-zsh-hook preexec _ac_fim
