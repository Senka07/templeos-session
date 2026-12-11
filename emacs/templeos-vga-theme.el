;;; templeos-vga-theme.el --- TempleOS look for Emacs, in the vga palette  -*- lexical-binding: t; -*-

;; Keywords: faces, theme, retro, vga, templeos
;; Package-Requires: ((emacs "26.1"))

;;; Commentary:
;; The original editor's look:
;;
;;   * Text in the color BLACK on WHITE, like the original's documents.
;;   * Syntax colors are the original editor's: DOC_COLOR_* in
;;     Kernel/KernelA.HH, applied by Adam/DolDoc/DocHighlight.HC.
;;   * No bold and no font sizes anywhere: the original font has a single
;;     weight and a single size.
;;
;; This file is also the model for the other palettes: session/emacs.py
;; copies it once per palette in data/palettes.json, swapping only the
;; values in the `let' below, into ~/.config/templeos/emacs.  The faces
;; use the colors by their names in the palette (BLACK, BLUE, ... WHITE),
;; never a color of their own, so they work in dark palettes too, where
;; BLACK is the light one.  Four colors are not in the palette and are
;; made from it: `tos-hl' and `tos-panel' (WHITE a little towards BLACK,
;; for the current line and pop-ups), `tos-dim' (a third of the way, for
;; line numbers: in vga it is LTGRAY, but in the dark palettes LTGRAY is
;; almost the background) and `tos-ink' (the darker of BLACK and WHITE,
;; for text on the bright highlights).

;;; Code:

(deftheme templeos-vga
  "TempleOS look, in the session's vga palette.")

(let ((class '((class color) (min-colors 89)))
      ;; --- The palette, in the original's order (0 to 15) -----------------
      (tos-black     "#000000")
      (tos-blue      "#0000AA")
      (tos-green     "#00AA00")
      (tos-cyan      "#00AAAA")
      (tos-red       "#AA0000")
      (tos-purple    "#AA00AA")
      (tos-brown     "#AA5500")
      (tos-ltgray    "#AAAAAA")
      (tos-dkgray    "#555555")
      (tos-ltblue    "#5555FF")
      (tos-ltgreen   "#55FF55")
      (tos-ltcyan    "#55FFFF")
      (tos-ltred     "#FF5555")
      (tos-ltpurple  "#FF55FF")
      (tos-yellow    "#FFFF55")
      (tos-white     "#FFFFFF")
      ;; --- Made from the palette ---------------------------------------
      (tos-hl        "#E6E6E6")   ; WHITE, 10% towards BLACK: current line, blocks
      (tos-panel     "#D6D6D6")   ; WHITE, 16% towards BLACK: pop-ups
      (tos-dim       "#AAAAAA")   ; WHITE, a third towards BLACK: line numbers
      (tos-ink       "#000000"))  ; the darker of BLACK and WHITE

  (custom-theme-set-faces
   'templeos-vga

   ;; --- Base ------------------------------------------------------------
   `(default             ((,class (:background ,tos-white :foreground ,tos-black))))
   `(cursor              ((,class (:background ,tos-black :foreground ,tos-yellow))))
   `(region              ((,class (:background ,tos-black :foreground ,tos-white :extend t))))
   `(highlight           ((,class (:background ,tos-yellow :foreground ,tos-ink))))
   `(hl-line             ((,class (:background ,tos-hl :extend t))))
   `(fringe              ((,class (:background ,tos-white :foreground ,tos-dim))))
   `(vertical-border     ((,class (:foreground ,tos-blue))))
   `(window-divider      ((,class (:foreground ,tos-blue))))
   `(window-divider-first-pixel ((,class (:foreground ,tos-blue))))
   `(window-divider-last-pixel  ((,class (:foreground ,tos-blue))))
   `(minibuffer-prompt   ((,class (:foreground ,tos-blue))))
   `(shadow              ((,class (:foreground ,tos-dkgray))))
   `(escape-glyph        ((,class (:foreground ,tos-purple))))
   `(homoglyph           ((,class (:foreground ,tos-purple))))
   `(secondary-selection ((,class (:background ,tos-panel :extend t))))
   `(match               ((,class (:background ,tos-yellow :foreground ,tos-ink))))
   `(trailing-whitespace ((,class (:background ,tos-ltred))))
   `(fill-column-indicator ((,class (:foreground ,tos-dim))))
   `(link                ((,class (:foreground ,tos-red :underline t))))
   `(link-visited        ((,class (:foreground ,tos-purple :underline t))))
   `(button              ((,class (:foreground ,tos-blue :underline t))))
   `(error               ((,class (:foreground ,tos-red))))
   `(warning             ((,class (:foreground ,tos-brown))))
   `(success             ((,class (:foreground ,tos-green))))

   ;; --- One font only, like the original --------------------------------
   ;; Without this, whatever inherits these faces changes font: the keys in
   ;; help messages, the splash screen, org code blocks.
   `(fixed-pitch         ((t nil)))
   `(fixed-pitch-serif   ((t nil)))
   `(variable-pitch      ((t nil)))

   ;; --- Line numbers ----------------------------------------------------
   `(line-number              ((,class (:background ,tos-white :foreground ,tos-dim))))
   `(line-number-current-line ((,class (:background ,tos-hl :foreground ,tos-blue))))
   `(line-number-major-tick   ((,class (:foreground ,tos-brown))))
   `(line-number-minor-tick   ((,class (:foreground ,tos-dim))))

   ;; --- Mode line and header (the original's title bars) ----------------
   `(mode-line          ((,class (:background ,tos-blue :foreground ,tos-white
                                  :box (:line-width 1 :color ,tos-blue)))))
   `(mode-line-inactive ((,class (:background ,tos-ltgray :foreground ,tos-black
                                  :box (:line-width 1 :color ,tos-ltgray)))))
   `(mode-line-highlight ((,class (:foreground ,tos-yellow :box nil))))
   `(mode-line-buffer-id ((,class (:foreground ,tos-yellow))))
   `(header-line        ((,class (:background ,tos-ltgray :foreground ,tos-black))))

   ;; --- Tab bar ---------------------------------------------------------
   `(tab-bar            ((,class (:background ,tos-ltgray :foreground ,tos-black))))
   `(tab-bar-tab        ((,class (:background ,tos-white :foreground ,tos-blue
                                  :box (:line-width 1 :color ,tos-blue)))))
   `(tab-bar-tab-inactive ((,class (:background ,tos-ltgray :foreground ,tos-dkgray
                                  :box (:line-width 1 :color ,tos-ltgray)))))

   ;; --- Search ----------------------------------------------------------
   `(isearch        ((,class (:background ,tos-yellow :foreground ,tos-ink))))
   `(isearch-fail   ((,class (:background ,tos-red :foreground ,tos-white))))
   `(lazy-highlight ((,class (:background ,tos-ltcyan :foreground ,tos-ink))))

   ;; --- Parens ----------------------------------------------------------
   `(show-paren-match            ((,class (:background ,tos-yellow :foreground ,tos-ink))))
   `(show-paren-match-expression ((,class (:background ,tos-hl))))
   `(show-paren-mismatch         ((,class (:background ,tos-red :foreground ,tos-white))))

   ;; --- Completions (built in) ------------------------------------------
   `(completions-common-part      ((,class (:foreground ,tos-blue))))
   `(completions-first-difference ((,class (:foreground ,tos-red))))
   `(completions-annotations      ((,class (:foreground ,tos-dkgray))))

   ;; --- font-lock: the original editor's colors -------------------------
   ;; Kernel/KernelA.HH (DOC_COLOR_*) and Adam/DolDoc/DocHighlight.HC.
   ;; There plain text is BLACK, and only these get a color: keywords and
   ;; built-in types (I64, U8, Bool: BLUE), functions (PURPLE), #define
   ;; names (CYAN), strings and characters (BROWN) and comments (GREEN).
   ;; Numbers, operators and variables stay in the text color.
   `(font-lock-keyword-face       ((,class (:foreground ,tos-blue))))
   `(font-lock-builtin-face       ((,class (:foreground ,tos-blue))))
   `(font-lock-type-face          ((,class (:foreground ,tos-blue))))
   `(font-lock-preprocessor-face  ((,class (:foreground ,tos-blue))))
   `(font-lock-comment-face       ((,class (:foreground ,tos-green))))
   `(font-lock-comment-delimiter-face ((,class (:foreground ,tos-green))))
   `(font-lock-doc-face           ((,class (:foreground ,tos-green))))
   `(font-lock-doc-markup-face    ((,class (:foreground ,tos-green))))
   `(font-lock-string-face        ((,class (:foreground ,tos-brown))))
   `(font-lock-escape-face        ((,class (:foreground ,tos-brown))))
   `(font-lock-regexp-grouping-backslash ((,class (:foreground ,tos-brown))))
   `(font-lock-regexp-grouping-construct ((,class (:foreground ,tos-brown))))
   `(font-lock-function-name-face ((,class (:foreground ,tos-purple))))
   `(font-lock-function-call-face ((,class (:foreground ,tos-purple))))
   `(font-lock-constant-face      ((,class (:foreground ,tos-cyan))))
   `(font-lock-warning-face       ((,class (:foreground ,tos-red))))
   `(font-lock-variable-name-face ((,class (:foreground ,tos-black))))
   `(font-lock-variable-use-face  ((,class (:foreground ,tos-black))))
   `(font-lock-negation-char-face ((,class (:foreground ,tos-black))))
   `(font-lock-number-face        ((,class (:foreground ,tos-black))))
   `(font-lock-operator-face      ((,class (:foreground ,tos-black))))
   `(font-lock-property-name-face ((,class (:foreground ,tos-black))))
   `(font-lock-property-use-face  ((,class (:foreground ,tos-black))))
   `(font-lock-bracket-face       ((,class (:foreground ,tos-black))))
   `(font-lock-delimiter-face     ((,class (:foreground ,tos-black))))
   `(font-lock-punctuation-face   ((,class (:foreground ,tos-black))))
   `(font-lock-misc-punctuation-face ((,class (:foreground ,tos-black))))

   ;; --- Vertico ---------------------------------------------------------
   `(vertico-current    ((,class (:background ,tos-ltcyan :foreground ,tos-ink :extend t))))
   `(vertico-group-title ((,class (:foreground ,tos-blue))))
   `(vertico-group-separator ((,class (:foreground ,tos-dim :strike-through t))))

   ;; --- Marginalia ------------------------------------------------------
   `(marginalia-key       ((,class (:foreground ,tos-blue))))
   `(marginalia-documentation ((,class (:foreground ,tos-green))))
   `(marginalia-file-name ((,class (:foreground ,tos-dkgray))))
   `(marginalia-size      ((,class (:foreground ,tos-brown))))
   `(marginalia-number    ((,class (:foreground ,tos-purple))))
   `(marginalia-modified  ((,class (:foreground ,tos-red))))
   `(marginalia-date      ((,class (:foreground ,tos-cyan))))

   ;; --- Consult ---------------------------------------------------------
   `(consult-preview-line     ((,class (:background ,tos-hl :extend t))))
   `(consult-preview-cursor   ((,class (:background ,tos-blue :foreground ,tos-white))))
   `(consult-file             ((,class (:foreground ,tos-black))))
   `(consult-line-number-prefix ((,class (:foreground ,tos-dim))))
   `(consult-bookmark         ((,class (:foreground ,tos-purple))))

   ;; --- Company ---------------------------------------------------------
   `(company-tooltip                  ((,class (:background ,tos-panel :foreground ,tos-black))))
   `(company-tooltip-selection        ((,class (:background ,tos-ltcyan :foreground ,tos-ink))))
   `(company-tooltip-common           ((,class (:foreground ,tos-blue))))
   `(company-tooltip-common-selection ((,class (:foreground ,tos-blue))))
   `(company-tooltip-annotation       ((,class (:foreground ,tos-dkgray))))
   `(company-scrollbar-bg             ((,class (:background ,tos-ltgray))))
   `(company-scrollbar-fg             ((,class (:background ,tos-blue))))
   `(company-preview                  ((,class (:foreground ,tos-dkgray))))
   `(company-preview-common           ((,class (:background ,tos-hl :foreground ,tos-blue))))

   ;; --- LSP -------------------------------------------------------------
   `(lsp-face-highlight-textual ((,class (:background ,tos-yellow :foreground ,tos-ink))))
   `(lsp-face-highlight-read    ((,class (:background ,tos-ltcyan :foreground ,tos-ink))))
   `(lsp-face-highlight-write   ((,class (:background ,tos-ltgreen :foreground ,tos-ink))))
   `(lsp-ui-doc-background      ((,class (:background ,tos-panel))))
   `(lsp-ui-sideline-code-action ((,class (:foreground ,tos-brown))))
   `(lsp-ui-sideline-symbol     ((,class (:foreground ,tos-dkgray :box (:line-width -1 :color ,tos-dkgray)))))
   `(lsp-ui-peek-highlight      ((,class (:background ,tos-yellow :foreground ,tos-ink))))
   `(lsp-headerline-breadcrumb-path-face ((,class (:foreground ,tos-dkgray))))
   `(lsp-headerline-breadcrumb-symbols-face ((,class (:foreground ,tos-blue))))

   ;; --- Flycheck --------------------------------------------------------
   `(flycheck-error   ((,class (:underline (:style wave :color ,tos-red)))))
   `(flycheck-warning ((,class (:underline (:style wave :color ,tos-brown)))))
   `(flycheck-info    ((,class (:underline (:style wave :color ,tos-blue)))))
   `(flycheck-fringe-error   ((,class (:foreground ,tos-red))))
   `(flycheck-fringe-warning ((,class (:foreground ,tos-brown))))
   `(flycheck-fringe-info    ((,class (:foreground ,tos-blue))))

   ;; --- Org (the headings go around the palette) ------------------------
   `(org-level-1        ((,class (:foreground ,tos-blue))))
   `(org-level-2        ((,class (:foreground ,tos-red))))
   `(org-level-3        ((,class (:foreground ,tos-purple))))
   `(org-level-4        ((,class (:foreground ,tos-brown))))
   `(org-level-5        ((,class (:foreground ,tos-cyan))))
   `(org-level-6        ((,class (:foreground ,tos-green))))
   `(org-level-7        ((,class (:foreground ,tos-dkgray))))
   `(org-level-8        ((,class (:foreground ,tos-black))))
   `(org-document-title ((,class (:foreground ,tos-blue))))
   `(org-document-info  ((,class (:foreground ,tos-dkgray))))
   `(org-block          ((,class (:background ,tos-hl :extend t))))
   `(org-block-begin-line ((,class (:background ,tos-hl :foreground ,tos-dkgray :extend t))))
   `(org-block-end-line   ((,class (:background ,tos-hl :foreground ,tos-dkgray :extend t))))
   `(org-code           ((,class (:foreground ,tos-red :background ,tos-hl))))
   `(org-verbatim       ((,class (:foreground ,tos-green))))
   `(org-table          ((,class (:foreground ,tos-blue))))
   `(org-link           ((,class (:foreground ,tos-red :underline t))))
   `(org-todo           ((,class (:foreground ,tos-red))))
   `(org-done           ((,class (:foreground ,tos-green))))
   `(org-headline-done  ((,class (:foreground ,tos-dkgray))))
   `(org-date           ((,class (:foreground ,tos-cyan :underline t))))
   `(org-special-keyword ((,class (:foreground ,tos-dkgray))))
   `(org-checkbox       ((,class (:foreground ,tos-blue))))
   `(org-ellipsis       ((,class (:foreground ,tos-brown :underline nil))))

   ;; --- Dired -----------------------------------------------------------
   `(dired-directory    ((,class (:foreground ,tos-blue))))
   `(dired-symlink      ((,class (:foreground ,tos-cyan))))
   `(dired-broken-symlink ((,class (:foreground ,tos-red))))
   `(dired-flagged      ((,class (:foreground ,tos-red))))
   `(dired-marked       ((,class (:foreground ,tos-purple))))
   `(dired-header       ((,class (:foreground ,tos-blue))))
   `(dired-ignored      ((,class (:foreground ,tos-dim))))

   ;; --- Diff and VC -----------------------------------------------------
   `(diff-added         ((,class (:foreground ,tos-green :background ,tos-hl :extend t))))
   `(diff-removed       ((,class (:foreground ,tos-red :background ,tos-hl :extend t))))
   `(diff-changed       ((,class (:foreground ,tos-brown :background ,tos-hl :extend t))))
   `(diff-header        ((,class (:background ,tos-panel :foreground ,tos-black))))
   `(diff-file-header   ((,class (:foreground ,tos-blue))))
   `(diff-hunk-header   ((,class (:background ,tos-panel :foreground ,tos-brown))))

   ;; --- Compilation -----------------------------------------------------
   `(compilation-error    ((,class (:foreground ,tos-red))))
   `(compilation-warning  ((,class (:foreground ,tos-brown))))
   `(compilation-info     ((,class (:foreground ,tos-green))))
   `(compilation-line-number ((,class (:foreground ,tos-blue))))
   `(compilation-mode-line-fail ((,class (:foreground ,tos-red))))
   `(compilation-mode-line-run  ((,class (:foreground ,tos-brown))))
   `(compilation-mode-line-exit ((,class (:foreground ,tos-green))))

   ;; --- Widgets and Customize -------------------------------------------
   `(widget-field       ((,class (:background ,tos-panel :foreground ,tos-black
                                  :box (:line-width 1 :color ,tos-dkgray)))))
   `(custom-state       ((,class (:foreground ,tos-green))))
   `(custom-group-tag   ((,class (:foreground ,tos-blue))))
   `(custom-variable-tag ((,class (:foreground ,tos-blue)))))

  (custom-theme-set-variables
   'templeos-vga
   `(ansi-color-names-vector
     [,tos-black ,tos-red ,tos-green ,tos-brown
      ,tos-blue ,tos-purple ,tos-cyan ,tos-ltgray])))

;;;###autoload
(when (and (boundp 'custom-theme-load-path) load-file-name)
  (add-to-list 'custom-theme-load-path
               (file-name-as-directory (file-name-directory load-file-name))))

(provide-theme 'templeos-vga)

;;; templeos-vga-theme.el ends here
