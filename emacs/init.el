;;; init.el --- a small, easy-going Emacs starter -*- lexical-binding: t; -*-
;;
;; Deliberately built-in only: no packages to download, works offline.
;; Machine-specific bits (name, email, mail transport) live in local.el,
;; which is untracked. Copy local.el.example there on a new machine.
;;
;; Validate:  emacs --batch -l init.el
;; Reload:    M-x load-file RET ~/.config/emacs/init.el
;; Key guide: ~/.config/emacs/README.md

;; ---------------------------------------------------------------------------
;; Identity + machine-local overrides
;; ---------------------------------------------------------------------------
(let ((local (expand-file-name "local.el" user-emacs-directory)))
  (when (file-exists-p local)
    (load local nil 'nomessage)))

;; ---------------------------------------------------------------------------
;; Files Emacs writes: keep them out of git
;; ---------------------------------------------------------------------------
(defvar my-var-dir (expand-file-name "var/" user-emacs-directory))
(dolist (sub '("backups/" "auto-save/" "eln-cache/"))
  (make-directory (expand-file-name sub my-var-dir) t))

(setq custom-file (expand-file-name "custom.el" user-emacs-directory)
      backup-directory-alist `(("." . ,(expand-file-name "backups/" my-var-dir)))
      auto-save-file-name-transforms
      `((".*" ,(expand-file-name "auto-save/" my-var-dir) t))
      auto-save-list-file-prefix (expand-file-name "auto-save/sessions-" my-var-dir)
      create-lockfiles nil
      backup-by-copying t
      delete-old-versions t
      kept-new-versions 6
      kept-old-versions 2
      version-control t)
(load custom-file 'noerror 'nomessage)

;; ---------------------------------------------------------------------------
;; Sensible defaults
;; ---------------------------------------------------------------------------
(setq-default tab-width 4
              indent-tabs-mode nil
              fill-column 80
              sentence-end-double-space nil)

(setq use-short-answers t
      confirm-kill-processes nil
      use-dialog-box nil
      ring-bell-function 'ignore
      require-final-newline t
      scroll-conservatively 101
      scroll-margin 4
      mouse-wheel-scroll-amount '(1 ((shift) . 5))
      mouse-wheel-progressive-speed nil
      help-window-select t
      enable-recursive-minibuffers t
      completion-ignore-case t
      read-file-name-completion-ignore-case t
      read-buffer-completion-ignore-case t
      completion-styles '(substring initials)
      window-resize-pixelwise t
      frame-resize-pixelwise t
      truncate-lines nil
      prettify-symbols-unprettify-at-point 'right-edge)

(setq-default cursor-in-non-selected-windows nil
              highlight-nonselected-windows nil)

;; Keep the cursor away from the very edge of the window.
(setq-default scroll-preserve-screen-position 'always)

;; ---------------------------------------------------------------------------
;; UI
;; ---------------------------------------------------------------------------
(blink-cursor-mode 1)
(column-number-mode 1)
(show-paren-mode 1)
(setq show-paren-style 'mixed
      show-paren-when-point-inside-paren t)
(delete-selection-mode 1)
(electric-pair-mode 1)
(electric-indent-mode 1)
(global-auto-revert-mode 1)
(setq auto-revert-verbose nil
      global-auto-revert-non-file-buffers t)
(savehist-mode 1)
(setq savehist-additional-variables '(search-ring regexp-search-ring))
(save-place-mode 1)
(recentf-mode 1)
(setq recentf-max-saved-items 200
      recentf-max-menu-items 25)
(global-so-long-mode 1)

;; Better scrolling; no accidental jump-to-middle.
(setq scroll-error-top-bottom t)

;; Font: fall back silently when the Nerd Font is not installed.
(when (display-graphic-p)
  (when (find-font (font-spec :family "JetBrainsMono Nerd Font"))
    (set-face-attribute 'default nil
                        :family "JetBrainsMono Nerd Font"
                        :height 120))
  (when (find-font (font-spec :family "Noto Color Emoji"))
    (set-fontset-font t 'emoji "Noto Color Emoji" nil 'prepend)))

;; Tokyo-Night-ish, but using the built-in Modus themes (no downloads).
(load-theme 'modus-vivendi t)

(defun my/toggle-theme ()
  "Switch between dark and light Modus themes."
  (interactive)
  (let ((dark (memq 'modus-vivendi custom-enabled-themes)))
    (mapc #'disable-theme custom-enabled-themes)
    (load-theme (if dark 'modus-operandi 'modus-vivendi) t)))

;; Which-key shows available follow-up keys after a prefix (Emacs 30+).
(when (require 'which-key nil t)
  (which-key-mode 1)
  (setq which-key-idle-delay 0.4))

;; Vertical, fuzzy-ish completion in the minibuffer (built in).
(fido-vertical-mode 1)
(setq icomplete-show-matches-on-no-input t
      completions-detailed t)

;; Short cheat sheet on the scratch buffer instead of a splash screen.
(setq initial-scratch-message
      ";; Emacs scratch — C-x C-s doesn't save this, C-x C-b lists buffers.\n\
;; C-g cancels anything. C-h ? for help. M-x for every command.\n\
;; C-c a agenda · C-c c capture · C-c t t theme · C-x p p project\n\n")

;; ---------------------------------------------------------------------------
;; Editing niceties
;; ---------------------------------------------------------------------------
(add-hook 'before-save-hook #'delete-trailing-whitespace)
(add-hook 'prog-mode-hook #'display-line-numbers-mode)
(add-hook 'prog-mode-hook #'subword-mode)
(add-hook 'text-mode-hook #'visual-line-mode)
(add-hook 'conf-mode-hook #'display-line-numbers-mode)

;; Don't split words at hyphens when filling.
(setq-default word-wrap t)

;; Reopen files at the last place.
(setq-default save-place t)

;; ---------------------------------------------------------------------------
;; Dired
;; ---------------------------------------------------------------------------
(with-eval-after-load 'dired
  (setq dired-dwim-target t
        dired-recursive-copies 'always
        dired-recursive-deletes 'top
        dired-listing-switches "-alh --group-directories-first"
        dired-kill-when-opening-new-dired-buffer t))

;; ---------------------------------------------------------------------------
;; Org mode: notes, tasks, agenda, journal, literate code
;; ---------------------------------------------------------------------------
(setq org-directory (expand-file-name "~/org/")
      org-default-notes-file (expand-file-name "inbox.org" org-directory)
      org-agenda-files (list org-directory)
      org-startup-folded 'content
      org-startup-indented t
      org-return-follows-link t
      org-hide-emphasis-markers t
      org-log-done 'time
      org-use-fast-todo-selection 'expert
      org-refile-targets '((org-agenda-files :maxlevel . 3))
      org-agenda-window-setup 'current-window
      org-agenda-span 'week
      org-agenda-start-on-weekday 1
      org-capture-bookmark nil
      org-confirm-babel-evaluate nil
      org-src-fontify-natively t
      org-src-tab-acts-natively t
      org-edit-src-content-indentation 0)

(dolist (dir (list org-directory))
  (make-directory dir t))

(setq org-todo-keywords
      '((sequence "TODO(t)" "NEXT(n)" "WAIT(w@/!)" "|" "DONE(d!)" "CANCELLED(c@)")))

(setq org-capture-templates
      `(("t" "Task" entry
         (file+headline ,(expand-file-name "inbox.org" org-directory) "Tasks")
         "* TODO %?\n%U" :empty-lines 1)
        ("n" "Note" entry
         (file+headline ,(expand-file-name "inbox.org" org-directory) "Notes")
         "* %?\n%U" :empty-lines 1)
        ("j" "Journal" entry
         (file+olp+datetree ,(expand-file-name "journal.org" org-directory))
         "* %?\nEntered on %U" :empty-lines 1)))

(with-eval-after-load 'org
  (org-babel-do-load-languages
   'org-babel-load-languages
   '((emacs-lisp . t) (shell . t) (python . t)))
  (require 'org-tempo))

;; ---------------------------------------------------------------------------
;; Coding: projects, treesit, eglot, compile
;; ---------------------------------------------------------------------------
(setq treesit-font-lock-level 4)

;; No grammars ship on Debian; install the ones you need once with:
;;   M-x treesit-install-language-grammar
;; then enable the matching *-ts-mode.

;; eglot: built-in language server client. Start with C-c e s (or M-x eglot).
(setq eglot-autoshutdown t
      eglot-sync-connect 1
      eglot-connect-timeout 30
      eglot-events-buffer-size 0)

(define-prefix-command 'my/code-map)
(global-set-key (kbd "C-c e") 'my/code-map)
(keymap-set my/code-map "s" #'eglot)
(keymap-set my/code-map "r" #'eglot-rename)
(keymap-set my/code-map "a" #'eglot-code-actions)
(keymap-set my/code-map "f" #'eglot-format)
(keymap-set my/code-map "d" #'eldoc-doc-buffer)

(setq compilation-scroll-output 'first-error)

;; Per-language defaults.
(setq js-indent-level 2
      typescript-indent-level 2
      css-indent-offset 2
      python-indent-offset 4
      python-shell-interpreter "python3")

;; ---------------------------------------------------------------------------
;; Global keybindings
;; ---------------------------------------------------------------------------
(global-set-key (kbd "C-x C-b") #'ibuffer)
(global-set-key (kbd "C-c b") #'compile)
(global-set-key (kbd "C-c i") #'imenu)
(global-set-key (kbd "C-c t t") #'my/toggle-theme)
(global-set-key (kbd "C-c t e")
                (lambda () (interactive)
                  (find-file (expand-file-name "init.el" user-emacs-directory))))
(global-set-key (kbd "<f5>") #'revert-buffer)

;; Org entry points (also bound by org itself once loaded).
(global-set-key (kbd "C-c a") #'org-agenda)
(global-set-key (kbd "C-c c") #'org-capture)
(global-set-key (kbd "C-c l") #'org-store-link)

;; ---------------------------------------------------------------------------
;; Emacs server: makes `emacsclient` reuse this instance
;; ---------------------------------------------------------------------------
(unless noninteractive
  (require 'server)
  (unless (server-running-p)
    (server-start)))
