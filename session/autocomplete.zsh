# TempleOS's AutoComplete in the session's zsh (the service is autocomplete.py).
#
# At each redraw of the line, if the word before the cursor changed, asks the
# service through the socket and keeps the suggestions:
#   Ctrl+F1..F10       replaces the word with suggestion F01..F10 (history and folder)
#   Ctrl+0..9          replaces it with dictionary word 0..9
#   Ctrl+Shift+0..9    shows its definition
#   Ctrl+Shift+F1..F10 opens in the reader the "source code" of suggestion F01..F10
# Ctrl+0..9, Ctrl+Shift+0..9 and Ctrl+Shift+F1..F10 come through the sequences
# the session's kitty.conf sends (a regular terminal doesn't tell Ctrl+1 from
# 1, and Ctrl+Shift+F1..F10 are kitty's own shortcuts).

zmodload zsh/net/socket 2>/dev/null || return 0
autoload -Uz add-zle-hook-widget add-zsh-hook

typeset -g _ac_fd= _ac_word=$'\0'
typeset -ga _ac_local _ac_dic
typeset -g _ac_sock=${XDG_RUNTIME_DIR:-/tmp}/templeos-ac-$UID-${DISPLAY//[^[:alnum:]]/}.sock

_ac_close() { [[ -n $_ac_fd ]] && exec {_ac_fd}>&-; _ac_fd= }

# One line to the service, the answer in REPLY. Without a service, or if it
# takes too long, gives up quietly (and closes: a late answer would misalign the others).
_ac_ask() {
  if [[ -z $_ac_fd ]]; then
    [[ -S $_ac_sock ]] || return 1
    zsocket $_ac_sock 2>/dev/null || return 1
    _ac_fd=$REPLY
  fi
  print -r -u $_ac_fd -- "$1" 2>/dev/null || { _ac_close; return 1 }
  read -r -t 0.3 -u $_ac_fd REPLY || { _ac_close; return 1 }
}

_ac_update() {
  local w=
  [[ $LBUFFER =~ '[A-Za-z0-9_][A-Za-z0-9_.-]*$' ]] && w=$MATCH
  [[ $w == $_ac_word ]] && return
  _ac_word=$w
  if _ac_ask $'Q\t'"${WINDOWID:-0}"$'\t'"$PWD"$'\t'"${HISTFILE:-}"$'\t'"$w"; then
    _ac_local=( "${(@ps:\x1f:)${REPLY%%$'\x1e'*}}" )
    _ac_dic=( "${(@ps:\x1f:)${REPLY#*$'\x1e'}}" )
  else
    _ac_local=() _ac_dic=()
  fi
}

_ac_end() {
  _ac_word=$'\0'
  _ac_ask $'E\t'"${WINDOWID:-0}"
}

# Replaces the word before the cursor with the chosen one
_ac_replace() {
  [[ -n $1 ]] || return 0
  LBUFFER=${LBUFFER[1,$(( ${#LBUFFER} - ${#_ac_word} ))]}$1
}

# In the original Ctrl+Shift+F1..F10 jump to where the word is defined in
# the code. In a shell: a file in the folder, the file itself; a command that
# is a script, the script; otherwise, the man page. The service opens the reader.
_ac_source() {
  local w=$1 p=
  [[ -n $w ]] || return 0
  if [[ -f $w ]]; then
    _ac_ask $'L\t'"LF:${w:a}"
  elif p=$(whence -p -- $w 2>/dev/null) && [[ $(head -c2 -- $p 2>/dev/null) == '#!' ]]; then
    _ac_ask $'L\t'"LF:$p"
  else
    _ac_ask $'L\t'"MP:$w"
  fi
}

() {
  local i
  local -a fs=( '\e[1;5P' '\e[1;5Q' '\e[1;5R' '\e[1;5S' '\e[15;5~' '\e[17;5~'
                '\e[18;5~' '\e[19;5~' '\e[20;5~' '\e[21;5~' )
  for i in {1..10}; do
    functions[_ac_f$i]="_ac_replace \"\${_ac_local[$i]}\""
    zle -N _ac_f$i
    bindkey -M emacs $fs[i] _ac_f$i
    bindkey -M viins $fs[i] _ac_f$i
  done
  for i in {1..10}; do
    functions[_ac_src$i]="_ac_source \"\${_ac_local[$i]}\""
    zle -N _ac_src$i
    bindkey -M emacs "\e[92$((i - 1))~" _ac_src$i
    bindkey -M viins "\e[92$((i - 1))~" _ac_src$i
  done
  for i in {0..9}; do
    functions[_ac_d$i]="_ac_replace \"\${_ac_dic[$((i + 1))]}\""
    functions[_ac_def$i]="[[ -n \${_ac_dic[$((i + 1))]} ]] && _ac_ask \$'D\\t'\"\${_ac_dic[$((i + 1))]}\""
    zle -N _ac_d$i
    zle -N _ac_def$i
    bindkey -M emacs "\e[90${i}~" _ac_d$i
    bindkey -M viins "\e[90${i}~" _ac_d$i
    bindkey -M emacs "\e[91${i}~" _ac_def$i
    bindkey -M viins "\e[91${i}~" _ac_def$i
  done
}

add-zle-hook-widget line-pre-redraw _ac_update
# Hide the window when running the command: in preexec, not with
# add-zle-hook-widget line-finish. With zsh-autosuggestions loaded, that
# hook gave "maximum nested function level reached" at each Enter.
add-zsh-hook preexec _ac_end
