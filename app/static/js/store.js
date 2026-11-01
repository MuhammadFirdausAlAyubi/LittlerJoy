document.addEventListener("DOMContentLoaded", () => {
    /* ---------- Bayangan header saat halaman di-scroll ---------- */
    const header = document.getElementById("site-header");

    if (header) {
        const updateHeader = () => {
            header.classList.toggle("is-scrolled", window.scrollY > 8);
        };
        updateHeader();
        window.addEventListener("scroll", updateHeader, { passive: true });
    }

    /* ---------- Carousel banner ---------- */
    const carousel = document.querySelector(".hero-carousel");

    if (carousel) {
        const slides = Array.from(carousel.querySelectorAll(".hero-slide"));
        const dots = Array.from(carousel.querySelectorAll(".hero-dot"));
        const previousButton = carousel.querySelector(".hero-prev");
        const nextButton = carousel.querySelector(".hero-next");
        const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

        let currentIndex = 0;
        let timer = null;

        function showSlide(index) {
            currentIndex = (index + slides.length) % slides.length;

            slides.forEach((slide, i) => {
                const active = i === currentIndex;
                slide.classList.toggle("active", active);
                slide.setAttribute("aria-hidden", String(!active));
            });

            dots.forEach((dot, i) => {
                const active = i === currentIndex;
                dot.classList.toggle("active", active);
                dot.setAttribute("aria-pressed", String(active));
            });
        }

        function stopAutoSlide() {
            if (timer !== null) {
                clearInterval(timer);
                timer = null;
            }
        }

        function startAutoSlide() {
            stopAutoSlide();
            if (reduceMotion || slides.length < 2) return;
            timer = setInterval(() => showSlide(currentIndex + 1), 5500);
        }

        previousButton?.addEventListener("click", () => {
            showSlide(currentIndex - 1);
            startAutoSlide();
        });

        nextButton?.addEventListener("click", () => {
            showSlide(currentIndex + 1);
            startAutoSlide();
        });

        dots.forEach((dot, index) => {
            dot.addEventListener("click", () => {
                showSlide(index);
                startAutoSlide();
            });
        });

        carousel.addEventListener("mouseenter", stopAutoSlide);
        carousel.addEventListener("mouseleave", startAutoSlide);
        carousel.addEventListener("focusin", stopAutoSlide);
        carousel.addEventListener("focusout", (event) => {
            if (!carousel.contains(event.relatedTarget)) {
                startAutoSlide();
            }
        });

        /* Geser di layar sentuh */
        let touchStartX = null;

        carousel.addEventListener("touchstart", (event) => {
            touchStartX = event.touches[0].clientX;
        }, { passive: true });

        carousel.addEventListener("touchend", (event) => {
            if (touchStartX === null) return;

            const diff = event.changedTouches[0].clientX - touchStartX;
            touchStartX = null;

            if (Math.abs(diff) > 50) {
                showSlide(diff < 0 ? currentIndex + 1 : currentIndex - 1);
                startAutoSlide();
            }
        });

        showSlide(0);
        startAutoSlide();
    }

    /* ---------- Tombol geser kategori ---------- */
    const scroller = document.getElementById("category-scroller");

    document.querySelectorAll(".scroll-btn").forEach((button) => {
        button.addEventListener("click", () => {
            if (!scroller) return;
            const direction = Number(button.dataset.scroll);
            scroller.scrollBy({
                left: direction * scroller.clientWidth * 0.8,
                behavior: "smooth"
            });
        });
    });

    /* ---------- Tombol wishlist (tampilan saja) ---------- */
    document.querySelectorAll(".wish-btn").forEach((button) => {
        button.addEventListener("click", () => {
            const on = button.classList.toggle("is-on");
            const icon = button.querySelector("i");

            button.setAttribute("aria-pressed", String(on));
            icon?.classList.toggle("bi-heart", !on);
            icon?.classList.toggle("bi-heart-fill", on);
        });
    });
});