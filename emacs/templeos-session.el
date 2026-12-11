;;; templeos-session.el --- Emacs follows the TempleOS session's palette  -*- lexical-binding: t; -*-

;;; Commentary:
;; session/emacs.py keeps, in ~/.config/templeos/emacs, one theme per
;; palette (templeos-vga, templeos-gray, templeos-amber, ...; templeos-own
;; when theme.json has colors of its own), a copy of this file, and a file
;; named "theme" with the theme that goes with the applied palette.  When
;; theme.json says "emacs": "keep" (the Settings window, Super+C, or
;; `Palette emacs keep' in the terminal), that file is empty, and Emacs
;; keeps whatever theme your init file gives it.
;;
;; In your init file, after loading your own theme:
;;
;;   (when (getenv "TEMPLEOS_SESSION")
;;     (load "~/.config/templeos/emacs/templeos-session" t t)
;;     (when (fboundp 'templeos-session-follow)
;;       (templeos-session-follow)))
;;
;; Or, to load only one theme at startup, your own as the fallback:
;;
;;   (unless (and (getenv "TEMPLEOS_SESSION")
;;                (load "~/.config/templeos/emacs/templeos-session" t t)
;;                (templeos-session-follow))
;;     (load-theme 'my-theme t))
;;
;; `templeos-session-follow' loads the session's theme now (it returns nil
;; when there is none) and keeps watching that file: a new palette changes
;; the theme of every Emacs already open, within a second.  The themes can
;; also be picked by hand, with M-x load-theme, in any session.

;;; Code:

(require 'filenotify)

(defvar templeos-session-dir
  (file-name-directory (or load-file-name buffer-file-name default-directory))
  "The folder with the themes and the file \"theme\".")

(defvar templeos-session--watch nil)
(defvar templeos-session--timer nil)

(defun templeos-session--wanted ()
  "The theme the session asks for, as a symbol, or nil."
  (let ((file (expand-file-name "theme" templeos-session-dir)))
    (when (file-readable-p file)
      (with-temp-buffer
        (insert-file-contents file)
        (let ((name (string-trim (buffer-string))))
          (when (string-match-p "\\`templeos-[a-z0-9-]+\\'" name)
            (intern name)))))))

(defun templeos-session-load ()
  "Load the theme the session asks for.  Return it, or nil if there is none."
  (let ((theme (templeos-session--wanted)))
    (when theme
      (condition-case err
          (progn
            (mapc #'disable-theme custom-enabled-themes)
            ;; load-theme reads the file again: templeos-own may have new colors
            (load-theme theme t)
            theme)
        (error (message "templeos-session: %s" (error-message-string err))
               nil)))))

(defun templeos-session--changed (event)
  "EVENT from the folder's watch: if it is about \"theme\", load it again."
  (when (member "theme" (mapcar (lambda (f) (and (stringp f) (file-name-nondirectory f)))
                                (nthcdr 2 event)))
    ;; one change is several events (written as theme.new, then renamed)
    (when (timerp templeos-session--timer)
      (cancel-timer templeos-session--timer))
    (setq templeos-session--timer (run-with-timer 0.3 nil #'templeos-session-load))))

(defun templeos-session-follow ()
  "Load the session's theme and keep following it.
Return the theme loaded, or nil if the session asks for none."
  (add-to-list 'custom-theme-load-path templeos-session-dir)
  (unless templeos-session--watch
    (setq templeos-session--watch
          (condition-case nil
              (file-notify-add-watch templeos-session-dir '(change)
                                     #'templeos-session--changed)
            ;; no file notifications here: the theme is only read at startup
            (error nil))))
  (templeos-session-load))

(provide 'templeos-session)

;;; templeos-session.el ends here
