;;; early-init.el --- pre-init tweaks -*- lexical-binding: t; -*-
;; Loaded before the package system and the GUI is built.

;; Faster startup: raise the GC threshold while init runs.
(setq gc-cons-threshold (* 128 1024 1024))

(add-hook 'emacs-startup-hook
          (lambda ()
            (setq gc-cons-threshold (* 32 1024 1024))
            (message "Emacs ready in %.2fs (%d GCs)"
                     (float-time (time-subtract after-init-time before-init-time))
                     gcs-done)))

;; No splash screen or startup echo area noise.
(setq inhibit-startup-screen t
      inhibit-startup-echo-area-message user-login-name
      initial-scratch-message nil)

;; Hide chrome before the first frame is drawn (avoids flicker).
(tool-bar-mode -1)
(scroll-bar-mode -1)
(menu-bar-mode 1)
