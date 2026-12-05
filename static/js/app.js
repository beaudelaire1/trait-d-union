/* ==============================================================================
   APP.JS — Trait d'Union Studio
   ==============================================================================
   Extracted from base.html inline <script> block for:
   - Better cacheability (immutable static file)
   - Elimination of unsafe-inline in CSP
   - Maintainability
   ============================================================================== */

// ============================================================================
// Alpine components (CSP-compatible build)
// ----------------------------------------------------------------------------
// Registered via the `alpine:init` event so they work with BOTH the current
// standard Alpine build AND the future `@alpinejs/csp` build. The CSP build
// forbids inline expressions in directives, so all logic must live here as
// named methods/getters referenced from the template (e.g. `x-data="faqAccordion"`,
// `@click="toggle(1)"`, `x-show="isOpen(1)"`).
// This lets templates be migrated file-by-file with zero production risk; the
// global build swap + removal of 'unsafe-eval' is the LAST step once every
// interactive surface has been migrated and browser-QA'd.
// ============================================================================
document.addEventListener('alpine:init', function () {
    var Alpine = window.Alpine;

    // FAQ accordion — single panel open at a time.
    Alpine.data('faqAccordion', function () {
        return {
            activeTab: null,
            toggle(n) { this.activeTab = this.activeTab === n ? null : n; },
            isOpen(n) { return this.activeTab === n; },
            chevron(n) { return this.activeTab === n ? 'rotate-180' : ''; },
        };
    });

    // Generic show-more / expandable block.
    Alpine.data('expandable', function () {
        return {
            expanded: false,
            toggle() { this.expanded = !this.expanded; },
            get collapsed() { return !this.expanded; },
            get rotatedClass() { return this.expanded ? 'rotated' : ''; },
            get rotate180Class() { return this.expanded ? 'rotate-180' : ''; },
        };
    });

    // Client portal shell — sidebar + optional notifications/filter state.
    Alpine.data('clientPortal', function () {
        return {
            sidebarOpen: true,
            showNotifications: false,
            activeFilter: 'all',
            init() { this.sidebarOpen = window.innerWidth > 1024; },
            toggleSidebar() { this.sidebarOpen = !this.sidebarOpen; },
            get notSidebarOpen() { return !this.sidebarOpen; },
            // class bindings (objet littéral interdit en CSP → getters de chaîne)
            get collapsedClass() { return this.sidebarOpen ? '' : 'collapsed'; },
            get expandedMainClass() { return this.sidebarOpen ? '' : 'expanded'; },
            get rotatedClass() { return this.sidebarOpen ? '' : 'rotated'; },
            get activeClass() { return this.sidebarOpen ? 'active' : ''; },
            // notifications
            toggleNotifications() { this.showNotifications = !this.showNotifications; },
            closeNotifications() { this.showNotifications = false; },
            // document filter
            setFilter(f) { this.activeFilter = f; },
            isFilter(f) { return this.activeFilter === f; },
            filterBtnClass(f) { return this.activeFilter === f ? 'btn-filter-active' : 'btn-filter'; },
            showDoc(type) { return this.activeFilter === 'all' || this.activeFilter === type; },
        };
    });

    // Notification bell counter (count provided via data-count attribute).
    Alpine.data('notificationWrapper', function () {
        return {
            count: 0,
            init() { this.count = parseInt(this.$el.dataset.count || '0', 10); },
            get hasCount() { return this.count > 0; },
            get hasNotificationsClass() { return this.count > 0 ? 'has-notifications' : ''; },
        };
    });

    // Dashboard quick-actions modal.
    Alpine.data('quickActions', function () {
        return {
            showModal: false,
            modalType: '',
            openModal(type) { this.showModal = true; this.modalType = type; },
            closeModal() { this.showModal = false; },
            isType(t) { return this.modalType === t; },
            get isSupportOrInvoice() { return this.modalType === 'support' || this.modalType === 'invoice'; },
        };
    });

    // New-request radio form.
    Alpine.data('requestForm', function () {
        return {
            requestType: 'quote',
            isType(t) { return this.requestType === t; },
            selectedClass(t) { return this.requestType === t ? 'selected' : ''; },
            get notQuote() { return this.requestType !== 'quote'; },
        };
    });

    // Simulator hub category filter.
    Alpine.data('toolFilter', function () {
        return {
            filter: 'all',
            set(f) { this.filter = f; },
            is(f) { return this.filter === f; },
            btnClass(f) {
                return this.filter === f
                    ? 'opacity-100 ring-2 ring-offset-2'
                    : 'opacity-60 hover:opacity-80';
            },
            // Carte visible si filtre 'all' OU si le filtre courant ∈ catégories de la carte.
            show(c1, c2, c3) {
                return this.filter === 'all'
                    || this.filter === c1 || this.filter === c2 || this.filter === c3;
            },
        };
    });

    // Report CTA buttons (dispatch the modal-open events without inline expressions).
    Alpine.data('reportCta', function () {
        return {
            openDownload() {
                window.dispatchEvent(new CustomEvent('open-report-modal', { detail: { delivery: 'download' } }));
            },
            openEmail() {
                window.dispatchEvent(new CustomEvent('open-report-modal', { detail: { delivery: 'email' } }));
            },
        };
    });

    // Diagnostic field profile selector (initial value via data-profile).
    Alpine.data('profileSelector', function () {
        return {
            profile: '',
            init() { this.profile = this.$el.dataset.profile || ''; },
            isProfile(k) { return this.profile === k; },
            ringClass(k) { return this.profile === k ? 'ring-2' : ''; },
            profileStyle(k) {
                return this.profile === k
                    ? 'border-color:#30d158; background:#30d15811;'
                    : 'border-color:#2a2a30; background:#18181c;';
            },
        };
    });
});

document.addEventListener('DOMContentLoaded', function () {

    // ============================================
    // LENIS — Buttery smooth scroll
    // ============================================
    const lenis = new Lenis({
        duration: 1.2,
        easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
        orientation: 'vertical',
        gestureOrientation: 'vertical',
        smoothWheel: true,
        wheelMultiplier: 0.8,
        touchMultiplier: 1.5,
        autoRaf: true,  // Built-in rAF management — no manual loop needed
    });

    // Pause Lenis on modals / overlays
    window.lenisInstance = lenis;

    // ============================================
    // HTMX Configuration - Simplified
    // ============================================

    // Only enable boost for specific elements, not globally
    // This prevents issues with full page navigation

    // Loading indicator for HTMX requests
    document.body.addEventListener('htmx:beforeRequest', function (evt) {
        document.body.classList.add('htmx-request');
        const target = evt.detail.elt;
        if (target.tagName === 'A' || target.tagName === 'BUTTON') {
            target.style.opacity = '0.7';
            target.style.pointerEvents = 'none';
        }
    });

    document.body.addEventListener('htmx:afterRequest', function (evt) {
        document.body.classList.remove('htmx-request');
        evt.detail.elt.style.opacity = '';
        evt.detail.elt.style.pointerEvents = '';
    });

    // HTMX 2 n'affiche pas les réponses 4xx : le visiteur ne voyait jamais
    // « Email invalide » ou « Trop de tentatives ». Les éléments marqués
    // data-swap-errors affichent le fragment d'erreur renvoyé par le serveur.
    // beforeSwap est émis sur la cible (hors du formulaire) : on retrouve le
    // formulaire émetteur via requestConfig.elt.
    function swapErrorsForm(evt) {
        const source = (evt.detail.requestConfig && evt.detail.requestConfig.elt) || evt.target;
        return source && source.closest ? source.closest('[data-swap-errors]') : null;
    }

    document.body.addEventListener('htmx:beforeSwap', function (evt) {
        const status = evt.detail.xhr.status;
        if (status >= 400 && status < 500 && swapErrorsForm(evt)) {
            evt.detail.shouldSwap = true;
            evt.detail.isError = false;
        }
    });

    // Erreur serveur (5xx) ou réseau : message explicite au lieu du silence.
    ['htmx:responseError', 'htmx:sendError'].forEach(function (name) {
        document.body.addEventListener(name, function (evt) {
            const status = evt.detail.xhr ? evt.detail.xhr.status : 0;
            if (status >= 400 && status < 500) return;  // déjà affiché via beforeSwap
            const form = swapErrorsForm(evt);
            const target = form && document.querySelector(form.getAttribute('hx-target'));
            if (target) {
                target.innerHTML = '<p class="text-red-400 text-sm">Le service est momentanément indisponible. Réessayez dans un instant.</p>';
            }
        });
    });

    // ============================================
    // MICRO-INTERACTIONS
    // ============================================

    // Smooth scroll to anchors
    document.querySelectorAll('a[href^="#"]').forEach(anchor => {
        anchor.addEventListener('click', function (e) {
            e.preventDefault();
            const target = document.querySelector(this.getAttribute('href'));
            if (target) {
                target.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
        });
    });

    // ============================================
    // IMMERSIVE SCROLL REVEAL SYSTEM
    // ============================================
    // Generic reveals (.reveal, .reveal-scale, .reveal-left, .reveal-right, .reveal-rotate, .reveal-clip)
    const revealElements = document.querySelectorAll('.reveal, .reveal-scale, .reveal-left, .reveal-right, .reveal-rotate, .reveal-clip');

    // .reveal-clip starts at clip-path: inset(100% 0 0 0). Chromium applies an
    // element's own clip-path when computing its intersection, so a fully
    // clipped element never intersects and would stay invisible forever. Those
    // elements are therefore watched through their parent, which is not clipped.
    const clipRevealsByProxy = new Map();
    const REVEAL_SELECTOR = '.reveal, .reveal-scale, .reveal-left, .reveal-right, .reveal-rotate, .reveal-clip';

    const activateReveal = (el) => {
        const delay = el.style.transitionDelay || el.style.animationDelay || '0s';
        const ms = parseFloat(delay) * 1000;
        setTimeout(() => el.classList.add('active'), ms);
    };

    const revealObserver = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                const target = entry.target;
                const proxied = clipRevealsByProxy.get(target);
                if (proxied) {
                    proxied.forEach(activateReveal);
                    clipRevealsByProxy.delete(target);
                }
                // The proxy may itself be a reveal element.
                if (!proxied || target.matches(REVEAL_SELECTOR)) {
                    activateReveal(target);
                }
                revealObserver.unobserve(target);
            }
        });
    }, {
        threshold: 0.08,
        rootMargin: '0px 0px -60px 0px'
    });

    const observeReveal = (el) => {
        const proxy = el.classList.contains('reveal-clip') ? el.parentElement : null;
        if (!proxy) {
            revealObserver.observe(el);
            return;
        }
        if (!clipRevealsByProxy.has(proxy)) {
            clipRevealsByProxy.set(proxy, new Set());
        }
        clipRevealsByProxy.get(proxy).add(el);
        revealObserver.observe(proxy);
    };

    revealElements.forEach(observeReveal);

    // The observer ignores the last 60px of the viewport (rootMargin). Content
    // sitting in those last pixels of the page — the footer's copyright line —
    // can never cross that line, so reveal whatever is on screen once the
    // visitor has reached the end of the page (or if the page does not scroll).
    const revealAtPageEnd = () => {
        const doc = document.documentElement;
        if (window.innerHeight + window.scrollY < doc.scrollHeight - 2) return;
        document.querySelectorAll(REVEAL_SELECTOR).forEach(el => {
            if (el.classList.contains('active')) return;
            const rect = el.getBoundingClientRect();
            if (rect.top < window.innerHeight && rect.bottom > 0) {
                el.classList.add('active');
            }
        });
    };
    window.addEventListener('scroll', revealAtPageEnd, { passive: true });
    window.addEventListener('load', revealAtPageEnd);

    // Suspense dividers — cinematic reveal with .active class
    const suspenseDividers = document.querySelectorAll('.suspense-divider');
    if (suspenseDividers.length > 0) {
        const dividerObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('active');
                    dividerObserver.unobserve(entry.target);
                }
            });
        }, { threshold: 0.3, rootMargin: '0px 0px -80px 0px' });
        suspenseDividers.forEach(d => dividerObserver.observe(d));
    }

    // Stagger children containers
    const staggerElements = document.querySelectorAll('.stagger-children');
    const staggerObserver = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('active');
                // Apply stagger delay to each child
                Array.from(entry.target.children).forEach((child, i) => {
                    child.style.transitionDelay = `${i * 0.12}s`;
                });
                staggerObserver.unobserve(entry.target);
            }
        });
    }, { threshold: 0.1, rootMargin: '0px 0px -40px 0px' });

    staggerElements.forEach(el => staggerObserver.observe(el));

    // ============================================
    // METHOD PAGE — Timeline Step-by-Step Reveal
    // ============================================
    const methodSteps = document.querySelectorAll('.method-step');
    const timelineProgress = document.getElementById('timeline-progress');

    if (methodSteps.length > 0) {
        // Timeline progress bar driven by scroll
        if (timelineProgress) {
            const timeline = document.getElementById('method-timeline');
            window.addEventListener('scroll', () => {
                if (!timeline) return;
                const rect = timeline.getBoundingClientRect();
                const totalHeight = rect.height;
                const scrolled = Math.max(0, -rect.top + window.innerHeight * 0.5);
                const progress = Math.min(1, scrolled / totalHeight);
                timelineProgress.style.transform = `scaleY(${progress})`;
                timelineProgress.style.transformOrigin = 'top';
            }, { passive: true });
        }

        // Each step reveals individually
        const stepObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    const step = entry.target;
                    const number = step.querySelector('.step-number');
                    const content = step.querySelector('.step-reveal');

                    // 1) Number pops in
                    if (number) {
                        setTimeout(() => number.classList.add('active'), 100);
                    }
                    // 2) Content slides in after number
                    if (content) {
                        setTimeout(() => content.classList.add('active'), 350);
                    }

                    stepObserver.unobserve(step);
                }
            });
        }, { threshold: 0.2, rootMargin: '0px 0px -80px 0px' });

        methodSteps.forEach(step => stepObserver.observe(step));
    }

    // ============================================
    // NAVBAR SCROLL EFFECT
    // ============================================
    const navbar = document.getElementById('navbar');
    let lastScroll = 0;

    window.addEventListener('scroll', () => {
        const currentScroll = window.pageYOffset;

        if (currentScroll > 50) {
            navbar.classList.add('navbar-scrolled');
        } else {
            navbar.classList.remove('navbar-scrolled');
        }

        lastScroll = currentScroll;
    }, { passive: true });

    // ============================================
    // IMMERSIVE CUSTOM CURSOR — hides OS cursor
    // ============================================
    if (window.matchMedia('(hover: hover) and (min-width: 1024px)').matches && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        // Hide OS cursor globally
        document.documentElement.classList.add('has-custom-cursor');

        const cursorDot = document.createElement('div');
        const cursorRing = document.createElement('div');
        cursorDot.className = 'cursor-dot';
        cursorRing.className = 'cursor-ring';
        document.body.appendChild(cursorDot);
        document.body.appendChild(cursorRing);

        let mouseX = -100, mouseY = -100;
        let ringX = -100, ringY = -100;
        let isVisible = false;

        document.addEventListener('mousemove', (e) => {
            mouseX = e.clientX;
            mouseY = e.clientY;
            cursorDot.style.left = mouseX + 'px';
            cursorDot.style.top = mouseY + 'px';
            if (!isVisible) {
                cursorDot.style.opacity = '1';
                cursorRing.style.opacity = '1';
                isVisible = true;
            }
        });

        // Hide cursor when leaving the window
        document.addEventListener('mouseleave', () => {
            cursorDot.style.opacity = '0';
            cursorRing.style.opacity = '0';
            isVisible = false;
        });

        // Smooth ring follow with lerp
        function animateRing() {
            ringX += (mouseX - ringX) * 0.12;
            ringY += (mouseY - ringY) * 0.12;
            cursorRing.style.left = ringX + 'px';
            cursorRing.style.top = ringY + 'px';
            requestAnimationFrame(animateRing);
        }
        animateRing();

        // Click feedback
        document.addEventListener('mousedown', () => {
            cursorDot.classList.add('clicking');
            cursorRing.classList.add('clicking');
        });
        document.addEventListener('mouseup', () => {
            cursorDot.classList.remove('clicking');
            cursorRing.classList.remove('clicking');
        });

        // Dynamic hover states
        function addCursorHovers() {
            // Standard interactive elements → ring grows
            document.querySelectorAll('a, button, .card-premium, .bento-item, input, textarea, select, .card-interactive, .faq-item').forEach(el => {
                el.addEventListener('mouseenter', () => {
                    cursorRing.classList.remove('hover-text');
                    cursorRing.classList.add('hover');
                });
                el.addEventListener('mouseleave', () => {
                    cursorRing.classList.remove('hover', 'hover-text');
                });
            });
            // Portfolio/case-study cards → ring becomes "Voir" button
            document.querySelectorAll('[data-cursor="view"], .portfolio-card, .case-study-card').forEach(el => {
                el.addEventListener('mouseenter', () => {
                    cursorRing.classList.remove('hover');
                    cursorRing.classList.add('hover-text');
                });
                el.addEventListener('mouseleave', () => {
                    cursorRing.classList.remove('hover-text');
                });
            });
        }
        addCursorHovers();

        // Re-bind after HTMX swaps
        document.body.addEventListener('htmx:afterSwap', addCursorHovers);
    }

    // ============================================
    // HTMX AFTERSWAP — Re-init animations on dynamic content
    // ============================================
    document.body.addEventListener('htmx:afterSettle', function (evt) {
        const target = evt.detail.target || document.body;
        // Re-observe reveal elements inside swapped content
        target.querySelectorAll(REVEAL_SELECTOR).forEach(el => {
            if (!el.classList.contains('active')) {
                observeReveal(el);
            }
        });
        // Re-observe stagger containers
        target.querySelectorAll('.stagger-children').forEach(el => {
            if (!el.classList.contains('active')) {
                staggerObserver.observe(el);
            }
        });
        // Re-bind card tilt
        target.querySelectorAll('.card-tilt').forEach(card => {
            if (!card.dataset.tiltBound) {
                card.dataset.tiltBound = 'true';
                card.addEventListener('mousemove', function (e) {
                    const rect = card.getBoundingClientRect();
                    const x = (e.clientX - rect.left) / rect.width;
                    const y = (e.clientY - rect.top) / rect.height;
                    const rotateX = (0.5 - y) * 8;
                    const rotateY = (x - 0.5) * 8;
                    card.style.transform = `perspective(800px) rotateX(${rotateX}deg) rotateY(${rotateY}deg)`;
                });
                card.addEventListener('mouseleave', function () {
                    card.style.transform = 'perspective(800px) rotateX(0) rotateY(0)';
                });
            }
        });
    });

    // ============================================
    // BENTO CARD MOUSE GLOW EFFECT
    // ============================================
    document.querySelectorAll('.bento-item').forEach(card => {
        card.addEventListener('mousemove', (e) => {
            const rect = card.getBoundingClientRect();
            const x = ((e.clientX - rect.left) / rect.width) * 100;
            const y = ((e.clientY - rect.top) / rect.height) * 100;
            card.style.setProperty('--mouse-x', x + '%');
            card.style.setProperty('--mouse-y', y + '%');
        });
    });

    // ============================================
    // PARALLAX — Subtle depth on background blobs
    // ============================================
    const parallaxElements = document.querySelectorAll('.parallax-slow');
    if (parallaxElements.length > 0 && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        let ticking = false;
        window.addEventListener('scroll', () => {
            if (!ticking) {
                requestAnimationFrame(() => {
                    const scrollY = window.pageYOffset;
                    parallaxElements.forEach(el => {
                        const speed = parseFloat(el.dataset.speed) || 0.3;
                        el.style.transform = `translateY(${scrollY * speed}px)`;
                    });
                    ticking = false;
                });
                ticking = true;
            }
        }, { passive: true });
    }

    // ============================================
    // CARD 3D TILT EFFECT — Premium hover
    // ============================================
    document.querySelectorAll('.card-tilt').forEach(card => {
        card.addEventListener('mousemove', (e) => {
            const rect = card.getBoundingClientRect();
            const x = (e.clientX - rect.left) / rect.width;
            const y = (e.clientY - rect.top) / rect.height;
            const tiltX = (0.5 - y) * 8;  // max 4deg
            const tiltY = (x - 0.5) * 8;
            card.style.transform = `perspective(800px) rotateX(${tiltX}deg) rotateY(${tiltY}deg) translateZ(4px)`;
        });
        card.addEventListener('mouseleave', () => {
            card.style.transform = 'perspective(800px) rotateX(0) rotateY(0) translateZ(0)';
        });
    });

    // ============================================
    // NUMBER COUNTER ANIMATION
    // ============================================
    const counters = document.querySelectorAll('.counter');
    const counterObserver = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting && !entry.target.dataset.counted) {
                entry.target.dataset.counted = 'true';
                const target = parseInt(entry.target.dataset.target);
                const suffix = entry.target.dataset.suffix || '';
                let current = 0;
                const increment = target / 50;
                const timer = setInterval(() => {
                    current += increment;
                    if (current >= target) {
                        entry.target.textContent = target + suffix;
                        clearInterval(timer);
                    } else {
                        entry.target.textContent = Math.floor(current) + suffix;
                    }
                }, 30);
            }
        });
    }, { threshold: 0.5 });

    counters.forEach(c => counterObserver.observe(c));

    // ============================================
    // VALIDATION INLINE & ARIA LIVE ANNOUNCEMENTS
    // ============================================

    // Créer un conteneur d'annonces pour les lecteurs d'écran
    (function initializeAccessibility() {
        // Conteneur aria-live pour annonces dynamiques
        if (!document.getElementById('aria-announcer')) {
            const announcer = document.createElement('div');
            announcer.id = 'aria-announcer';
            announcer.className = 'sr-only-announce';
            announcer.setAttribute('aria-live', 'polite');
            announcer.setAttribute('aria-atomic', 'true');
            document.body.appendChild(announcer);
        }

        // Fonction d'annonce accessible
        window.announce = function (message, priority = 'polite') {
            const announcer = document.getElementById('aria-announcer');
            if (announcer) {
                announcer.setAttribute('aria-live', priority);
                announcer.textContent = '';
                setTimeout(() => {
                    announcer.textContent = message;
                }, 100);
            }
        };

        // Validation en temps réel pour les formulaires
        const forms = document.querySelectorAll('form:not(.no-validate)');
        forms.forEach(form => {
            // État de chargement lors de la soumission — UNIQUEMENT pour les
            // formulaires classiques qui rechargent la page. Les formulaires
            // HTMX (newsletter) et Alpine/fetch (rapport simulateur) annulent
            // l'envoi natif (preventDefault) et gèrent leur propre état : leur
            // appliquer ce spinner le laissait tourner indéfiniment, puisque la
            // page ne se recharge jamais. On décide après les autres écouteurs.
            form.addEventListener('submit', function (e) {
                setTimeout(() => {
                    if (e.defaultPrevented) return;
                    const submitBtn = form.querySelector('button[type="submit"]');
                    if (!submitBtn || submitBtn.hasAttribute('data-no-loading')) return;
                    submitBtn.setAttribute('disabled', 'true');
                    submitBtn.setAttribute('aria-busy', 'true');

                    // Annonce pour lecteurs d'écran
                    window.announce('Envoi en cours, veuillez patienter', 'assertive');

                    // Restaurer après 30s maximum (sécurité)
                    setTimeout(() => {
                        submitBtn.removeAttribute('disabled');
                        submitBtn.removeAttribute('aria-busy');
                    }, 30000);
                }, 0);
            });

            // Validation des inputs en temps réel
            const inputs = form.querySelectorAll('input[required], textarea[required], select[required]');
            inputs.forEach(input => {
                // Ajouter attribut aria-required
                input.setAttribute('aria-required', 'true');

                // Valider au blur
                input.addEventListener('blur', function () {
                    validateInput(this);
                });

                // Valider pendant la saisie (debounced)
                let timeout;
                input.addEventListener('input', function () {
                    clearTimeout(timeout);
                    timeout = setTimeout(() => {
                        if (this.value.length > 0) {
                            validateInput(this);
                        }
                    }, 500);
                });
            });
        });

        // Fonction de validation d'input
        function validateInput(input) {
            const value = input.value.trim();
            const type = input.type;
            let isValid = true;
            let message = '';

            // Validation selon le type
            if (input.hasAttribute('required') && !value) {
                isValid = false;
                message = 'Ce champ est requis';
            } else if (type === 'email' && value) {
                const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
                isValid = emailRegex.test(value);
                message = isValid ? 'Email valide' : 'Format email invalide';
            } else if (type === 'tel' && value) {
                const telRegex = /^[\d\s\-\+\(\)]+$/;
                isValid = telRegex.test(value);
                message = isValid ? 'Numéro valide' : 'Format téléphone invalide';
            } else if (input.hasAttribute('minlength') && value) {
                const minLength = parseInt(input.getAttribute('minlength'));
                isValid = value.length >= minLength;
                message = isValid ? 'Longueur suffisante' : `Minimum ${minLength} caractères`;
            } else if (value) {
                isValid = true;
                message = 'Champ valide';
            }

            // Appliquer les classes visuelles
            input.classList.remove('valid', 'invalid');
            if (value) {
                input.classList.add(isValid ? 'valid' : 'invalid');
                input.setAttribute('aria-invalid', !isValid);
            }

            // Wrapper parent pour icône
            const wrapper = input.closest('.input-wrapper');
            if (wrapper && value) {
                wrapper.classList.remove('has-success', 'has-error');
                wrapper.classList.add(isValid ? 'has-success' : 'has-error');
            }

            // Afficher message si erreur
            let messageEl = input.parentElement.querySelector('.form-message');
            if (!isValid && value) {
                if (!messageEl) {
                    messageEl = document.createElement('div');
                    messageEl.className = 'form-message error';
                    messageEl.setAttribute('role', 'alert');
                    input.parentElement.appendChild(messageEl);
                }
                messageEl.innerHTML = `<span>⚠</span><span>${message}</span>`;
                messageEl.classList.remove('success');
                messageEl.classList.add('error');

                // Annonce pour lecteurs d'écran
                window.announce(`Erreur : ${message}`, 'assertive');
            } else if (messageEl) {
                messageEl.remove();
            }

            return isValid;
        }

        // Exposer la fonction globalement pour usage externe
        window.validateInput = validateInput;
    })();

    // ============================================
    // EMAIL OBFUSCATION (Anti-Spam Protection)
    // ============================================
    // Décode les emails encodés Base64 dans les liens .tus-email-link
    // Exécuté une seule fois au chargement de la page
    (function () {
        function decodeEmails() {
            const links = document.querySelectorAll('.tus-email-link[data-email]');
            links.forEach(link => {
                try {
                    const encoded = link.getAttribute('data-email');
                    const decoded = atob(encoded); // Décodage Base64
                    const label = link.getAttribute('data-label') || 'Nous écrire';
                    link.href = 'mailto:' + decoded;
                    link.textContent = label;
                    link.removeAttribute('data-email'); // Nettoyer après utilisation
                } catch (e) {
                    console.warn('⚠️ Erreur décodage email:', e);
                    link.textContent = 'Nous contacter';
                    link.href = '/contact/';
                }
            });
        }

        // Exécuter immédiatement
        decodeEmails();
    })();

}); // fin DOMContentLoaded
