/* FurnishFusion Frontend Interactivity */
(function () {
  "use strict";

  const I18N = window.FF_I18N || {};
  function msg(key, fallback) {
    return I18N[key] || fallback;
  }

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function showToast(message) {
    const container = document.getElementById("toastContainer");
    if (!container || !message) return;
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(function () {
      toast.style.opacity = "0";
      toast.style.transition = "opacity 0.25s ease";
      setTimeout(function () {
        toast.remove();
      }, 260);
    }, 2800);
  }

  // Mobile navigation drawer
  const mobileBtn = document.getElementById("mobileMenuBtn");
  const mobileDrawer = document.getElementById("mobileDrawer");
  if (mobileBtn && mobileDrawer) {
    mobileBtn.addEventListener("click", function () {
      const isOpen = mobileDrawer.classList.toggle("open");
      mobileBtn.setAttribute("aria-expanded", String(isOpen));
      mobileDrawer.setAttribute("aria-hidden", String(!isOpen));
    });
  }

  // Dismiss flash messages
  document.querySelectorAll(".flash-close").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const alertBox = btn.closest(".flash-alert");
      if (alertBox) alertBox.remove();
    });
  });

  // Quantity stepper on product detail page
  document.querySelectorAll("[data-qty-delta]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const input = document.getElementById("detailQty");
      if (!input) return;
      const delta = parseInt(btn.getAttribute("data-qty-delta"), 10) || 0;
      const current = parseInt(input.value, 10) || 1;
      const maxVal = parseInt(input.getAttribute("max"), 10) || 20;
      const nextVal = Math.max(1, Math.min(maxVal, current + delta));
      input.value = String(nextVal);
    });
  });

  // AJAX Add to Cart with CSRF header (bypassed cleanly when Buy Now button triggers formaction="/buy-now")
  document.querySelectorAll(".add-to-cart-form").forEach(function (form) {
    form.addEventListener("submit", async function (event) {
      if (event.submitter && event.submitter.hasAttribute("data-buy-now-submit")) {
        return;
      }
      event.preventDefault();
      const submitBtn = form.querySelector("button[type='submit']");
      const originalText = submitBtn ? submitBtn.textContent : "";
      if (submitBtn) submitBtn.disabled = true;

      try {
        const formData = new FormData(form);
        const response = await fetch(form.action, {
          method: "POST",
          headers: {
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRFToken": getCsrfToken(),
            Accept: "application/json",
          },
          body: formData,
        });
        const data = await response.json();
        if (response.ok && data.ok) {
          const cartBadge = document.getElementById("cartBadge");
          if (cartBadge && typeof data.cart_count !== "undefined") {
            cartBadge.textContent = String(data.cart_count);
          }
          showToast(data.message || msg("added_to_cart", "Added to cart."));
          if (submitBtn) {
            submitBtn.textContent = msg("added", "Added");
            setTimeout(function () {
              submitBtn.textContent = originalText;
            }, 1200);
          }
        } else {
          showToast(data.error || msg("cart_error", "Unable to add item to cart."));
        }
      } catch (err) {
        form.submit();
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  });

  // AJAX Wishlist Toggle with CSRF header
  document.querySelectorAll("[data-wishlist-toggle]").forEach(function (btn) {
    btn.addEventListener("click", async function () {
      const productId = btn.getAttribute("data-wishlist-toggle");
      if (!productId) return;

      try {
        const response = await fetch("/wishlist/toggle", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRFToken": getCsrfToken(),
            Accept: "application/json",
          },
          body: JSON.stringify({ product_id: productId }),
        });
        const data = await response.json();
        if (response.ok && data.ok) {
          document
            .querySelectorAll('[data-wishlist-toggle="' + productId + '"]')
            .forEach(function (target) {
              target.classList.toggle("is-saved", Boolean(data.saved));
              if (target.hasAttribute("data-wishlist-label")) {
                target.textContent = data.saved
                  ? msg("saved_wishlist", "Saved in Wishlist")
                  : msg("save_wishlist", "Save to Wishlist");
              }
            });

          const wishlistBadge = document.getElementById("wishlistBadge");
          if (wishlistBadge && typeof data.wishlist_count !== "undefined") {
            wishlistBadge.textContent = String(data.wishlist_count);
          }
          showToast(data.message);
        }
      } catch (err) {
        showToast(msg("update_failed", "Could not update wishlist. Please try again."));
      }
    });
  });

  // Demo credentials fill buttons on Login page
  const demoBtn = document.getElementById("fillDemoLoginBtn");
  if (demoBtn) {
    demoBtn.addEventListener("click", function () {
      const emailInput = document.getElementById("email");
      const passwordInput = document.getElementById("password");
      if (emailInput) emailInput.value = "demo@furnishfusion.com";
      if (passwordInput) passwordInput.value = "Furnish2026!";
      showToast("Demo customer credentials filled.");
    });
  }

  const adminDemoBtn = document.getElementById("fillAdminLoginBtn");
  if (adminDemoBtn) {
    adminDemoBtn.addEventListener("click", function () {
      const emailInput = document.getElementById("email");
      const passwordInput = document.getElementById("password");
      if (emailInput) emailInput.value = "admin@furnishfusion.com";
      if (passwordInput) passwordInput.value = "AdminFusion2026!";
      showToast("Demo admin credentials filled.");
    });
  }

  // Complete My Room category presets when room_type changes
  const completeRoomForm = document.getElementById("completeRoomForm");
  if (completeRoomForm) {
    const roomSelect = completeRoomForm.querySelector("#room_type");
    const presetMap = {
      Bedroom: ["Beds", "Wardrobes", "Chairs", "Bookshelves", "Shelves"],
      "Living Room": ["Sofas", "Coffee Tables", "Chairs", "Cabinets", "Bookshelves"],
      "Dining Room": ["Dining Tables", "Chairs", "Cabinets", "Shelves"],
      "Study Room": ["Study Tables", "Chairs", "Bookshelves", "Shelves"],
    };
    if (roomSelect) {
      roomSelect.addEventListener("change", function () {
        const cats = presetMap[roomSelect.value] || [];
        completeRoomForm
          .querySelectorAll('input[name="categories"]')
          .forEach(function (cb) {
            cb.checked = cats.includes(cb.value);
          });
      });
    }
  }

  // Homepage Hero Photography Carousel
  const heroCarousel = document.querySelector("[data-hero-carousel]");
  if (heroCarousel) {
    const slides = heroCarousel.querySelectorAll(".hero-slide");
    const dots = heroCarousel.querySelectorAll("[data-hero-dot]");
    let idx = 0;

    function showHeroSlide(nextIdx) {
      if (!slides.length) return;
      idx = (nextIdx + slides.length) % slides.length;
      slides.forEach((s, i) => s.classList.toggle("is-active", i === idx));
      dots.forEach((d, i) => d.classList.toggle("is-active", i === idx));
    }

    const prevBtn = heroCarousel.querySelector("[data-hero-prev]");
    const nextBtn = heroCarousel.querySelector("[data-hero-next]");
    if (prevBtn) prevBtn.addEventListener("click", () => showHeroSlide(idx - 1));
    if (nextBtn) nextBtn.addEventListener("click", () => showHeroSlide(idx + 1));
    dots.forEach((dot) => {
      dot.addEventListener("click", () => {
        showHeroSlide(parseInt(dot.getAttribute("data-hero-dot"), 10) || 0);
      });
    });
    setInterval(() => showHeroSlide(idx + 1), 6000);
  }

  // Horizontal Carousels (Trending Furniture & Wood Textures)
  document.querySelectorAll("[data-carousel-prev]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const track = document.getElementById(btn.getAttribute("data-carousel-prev"));
      if (track) track.scrollBy({ left: -340, behavior: "smooth" });
    });
  });
  document.querySelectorAll("[data-carousel-next]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const track = document.getElementById(btn.getAttribute("data-carousel-next"));
      if (track) track.scrollBy({ left: 340, behavior: "smooth" });
    });
  });

  // Product Detail Swipeable Multi-Image Gallery & Clickable Thumbnails
  const galleryTrack = document.getElementById("detailGalleryTrack");
  const detailMainCaption = document.getElementById("detailMainCaption");
  const detailCounter = document.getElementById("detailGalleryCounter");
  if (galleryTrack) {
    const slides = Array.from(galleryTrack.querySelectorAll(".detail-gallery-slide"));
    const thumbBtns = Array.from(document.querySelectorAll("[data-gallery-index]"));
    let activeSlide = 0;

    function goToSlide(idx) {
      if (!slides.length) return;
      activeSlide = (idx + slides.length) % slides.length;
      galleryTrack.style.transform = "translateX(-" + activeSlide * 100 + "%)";
      const cap = slides[activeSlide].getAttribute("data-slide-caption");
      if (detailMainCaption && cap) detailMainCaption.textContent = cap;
      if (detailCounter) detailCounter.textContent = (activeSlide + 1) + " / " + slides.length;
      thumbBtns.forEach(function (btn, i) {
        btn.classList.toggle("is-active", i === activeSlide);
      });
    }

    thumbBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const idx = parseInt(btn.getAttribute("data-gallery-index"), 10) || 0;
        goToSlide(idx);
      });
    });

    const prevGallery = document.getElementById("galleryPrevBtn");
    const nextGallery = document.getElementById("galleryNextBtn");
    if (prevGallery) prevGallery.addEventListener("click", () => goToSlide(activeSlide - 1));
    if (nextGallery) nextGallery.addEventListener("click", () => goToSlide(activeSlide + 1));

    // Touch & pointer swipe support on mobile/tablet/desktop
    const galleryBox = document.getElementById("detailGallery");
    if (galleryBox) {
      let startX = null;
      galleryBox.addEventListener("touchstart", function (ev) {
        if (ev.touches && ev.touches.length === 1) startX = ev.touches[0].clientX;
      }, { passive: true });
      galleryBox.addEventListener("touchend", function (ev) {
        if (startX === null || !ev.changedTouches || !ev.changedTouches.length) return;
        const dx = ev.changedTouches[0].clientX - startX;
        if (Math.abs(dx) > 36) goToSlide(dx < 0 ? activeSlide + 1 : activeSlide - 1);
        startX = null;
      }, { passive: true });
    }
  }

  // Review Helpful / Not Helpful Voting & See All Toggle
  document.querySelectorAll("[data-review-vote]").forEach(function (btn) {
    btn.addEventListener("click", async function () {
      const reviewId = btn.getAttribute("data-review-vote");
      const voteType = btn.getAttribute("data-vote-type");
      if (!reviewId || !voteType) return;
      try {
        const res = await fetch("/reviews/" + encodeURIComponent(reviewId) + "/vote", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRFToken": getCsrfToken(),
            Accept: "application/json",
          },
          body: JSON.stringify({ vote_type: voteType }),
        });
        const data = await res.json();
        if (res.ok && data.ok) {
          const card = btn.closest("[data-review-card]");
          if (card) {
            const hSpan = card.querySelector("[data-helpful-count]");
            const nhSpan = card.querySelector("[data-not-helpful-count]");
            if (hSpan) hSpan.textContent = String(data.helpful_count);
            if (nhSpan) nhSpan.textContent = String(data.not_helpful_count);
            card.querySelectorAll("[data-review-vote]").forEach(function (b) {
              b.classList.toggle("is-voted", b.getAttribute("data-vote-type") === data.viewer_vote);
            });
          }
        }
      } catch (e) {
        showToast(msg("update_failed", "Could not save vote. Please try again."));
      }
    });
  });

  const seeAllBtn = document.getElementById("seeAllReviewsBtn");
  if (seeAllBtn) {
    seeAllBtn.addEventListener("click", function () {
      document.querySelectorAll(".review-extra").forEach(function (el) {
        el.classList.remove("is-hidden");
      });
      seeAllBtn.style.display = "none";
    });
  }

  // Homepage Collection Tabs (Solid Wood / Teak / Sheesham / Walnut & Luxury / Budget / Modern / Traditional)
  document.querySelectorAll("[data-tab-section]").forEach(function (section) {
    const buttons = section.querySelectorAll("[data-tab-target]");
    const panels = section.querySelectorAll(".tab-panel");
    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const targetId = btn.getAttribute("data-tab-target");
        buttons.forEach((b) => b.classList.remove("active"));
        panels.forEach((p) => p.classList.remove("is-active"));
        btn.classList.add("active");
        const targetPanel = section.querySelector("#" + targetId);
        if (targetPanel) targetPanel.classList.add("is-active");
      });
    });
  });

  // Live Delivery Fee, GST & Total update on Checkout page
  const deliverySelect = document.getElementById("delivery_option");
  const checkoutFee = document.getElementById("checkoutDeliveryFee");
  const checkoutTax = document.getElementById("checkoutTax");
  const checkoutTotal = document.getElementById("checkoutTotal");
  if (deliverySelect && checkoutFee && checkoutTotal) {
    deliverySelect.addEventListener("change", async function () {
      try {
        const chkMode = deliverySelect.getAttribute("data-checkout-mode") || "cart";
        const res = await fetch(
          "/api/cart?delivery=" + encodeURIComponent(deliverySelect.value) + "&mode=" + encodeURIComponent(chkMode),
          { headers: { Accept: "application/json" } }
        );
        const data = await res.json();
        if (res.ok && data && data.totals) {
          const fee = Number(data.totals.shipping_fee || 0);
          const tax = Number(data.totals.tax_amount || 0);
          const total = Number(data.totals.total || 0);
          if (checkoutTax) checkoutTax.textContent = "₹" + tax.toLocaleString("en-IN");
          checkoutFee.textContent =
            fee === 0 ? "Complimentary" : "₹" + fee.toLocaleString("en-IN");
          checkoutTotal.textContent = "₹" + total.toLocaleString("en-IN");
        }
      } catch (e) {
        // Fallback: server computes authoritative delivery total on form submit
      }
    });
  }

  // Client-side RGB tone sampling for JPEG/WebP uploads in AI Studio
  document.querySelectorAll("input[type='file'][data-sample-rgb]").forEach(function (input) {
    input.addEventListener("change", function () {
      const targetId = input.getAttribute("data-sample-rgb");
      const hidden = targetId ? document.getElementById(targetId) : null;
      const file = input.files && input.files[0];
      if (!hidden || !file) return;

      const reader = new FileReader();
      reader.onload = function (ev) {
        const img = new Image();
        img.onload = function () {
          try {
            const canvas = document.createElement("canvas");
            canvas.width = 24;
            canvas.height = 24;
            const ctx = canvas.getContext("2d");
            if (!ctx) return;
            ctx.drawImage(img, 0, 0, 24, 24);
            const data = ctx.getImageData(0, 0, 24, 24).data;
            let r = 0, g = 0, b = 0, count = 0;
            for (let i = 0; i < data.length; i += 4) {
              r += data[i];
              g += data[i + 1];
              b += data[i + 2];
              count += 1;
            }
            if (count > 0) {
              hidden.value = [
                Math.round(r / count),
                Math.round(g / count),
                Math.round(b / count),
              ].join(",");
            }
          } catch (e) {
            hidden.value = "";
          }
        };
        if (ev.target && typeof ev.target.result === "string") {
          img.src = ev.target.result;
        }
      };
      reader.readAsDataURL(file);
    });
  });

  // Show / Hide Password Toggle
  document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const targetId = btn.getAttribute("data-toggle-password");
      const input = targetId ? document.getElementById(targetId) : null;
      if (!input) return;
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      btn.textContent = isHidden ? "Hide" : "Show";
      btn.setAttribute("aria-pressed", String(isHidden));
    });
  });

  // Header Account Dropdown Menu
  const accountBtn = document.getElementById("accountMenuBtn");
  const accountDropdown = document.getElementById("accountDropdown");
  const accountWrap = document.getElementById("accountMenuWrap");
  if (accountBtn && accountDropdown) {
    accountBtn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      const willOpen = accountDropdown.hasAttribute("hidden");
      if (willOpen) {
        accountDropdown.removeAttribute("hidden");
        accountBtn.setAttribute("aria-expanded", "true");
      } else {
        accountDropdown.setAttribute("hidden", "");
        accountBtn.setAttribute("aria-expanded", "false");
      }
    });
    document.addEventListener("click", function (ev) {
      if (accountWrap && !accountWrap.contains(ev.target)) {
        accountDropdown.setAttribute("hidden", "");
        accountBtn.setAttribute("aria-expanded", "false");
      }
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        accountDropdown.setAttribute("hidden", "");
        accountBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  // Advanced Live Search Suggestions, Recent Search History & Clear Controls
  function syncClearButtons() {
    document.querySelectorAll("[data-ff-search-input]").forEach(function (inp) {
      const wrap = inp.closest(".ff-search-input-wrap");
      const clearBtn = wrap ? wrap.querySelector("[data-ff-search-clear]") : null;
      if (clearBtn) {
        if (inp.value.trim().length > 0) clearBtn.removeAttribute("hidden");
        else clearBtn.setAttribute("hidden", "");
      }
    });
  }

  function buildSuggestionSection(titleText, clearBtnFn) {
    const sec = document.createElement("div");
    sec.className = "ff-suggest-section";
    const head = document.createElement("div");
    head.className = "ff-suggest-head";
    const titleSpan = document.createElement("span");
    titleSpan.textContent = titleText;
    head.appendChild(titleSpan);
    if (clearBtnFn) {
      const clr = document.createElement("button");
      clr.type = "button";
      clr.className = "btn-link-muted";
      clr.textContent = "Clear History";
      clr.addEventListener("click", function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        clearBtnFn();
      });
      head.appendChild(clr);
    }
    sec.appendChild(head);
    return sec;
  }

  document.querySelectorAll("[data-ff-search-input]").forEach(function (input) {
    const form = input.closest("form");
    const wrap = input.closest(".ff-search-input-wrap");
    const clearBtn = wrap ? wrap.querySelector("[data-ff-search-clear]") : null;
    const dropdown = form ? form.querySelector("[data-ff-search-dropdown]") : null;
    let debounceTimer = null;

    if (clearBtn) {
      clearBtn.addEventListener("click", function () {
        input.value = "";
        syncClearButtons();
        if (dropdown) dropdown.setAttribute("hidden", "");
        input.focus();
      });
    }

    async function loadSuggestions(queryText) {
      if (!dropdown) return;
      try {
        const res = await fetch("/api/search/suggest?q=" + encodeURIComponent(queryText), {
          headers: { Accept: "application/json" },
        });
        const data = await res.json();
        if (!res.ok || !data.ok) return;

        dropdown.innerHTML = "";
        let hasItems = false;

        if ((!queryText || queryText.length < 2) && Array.isArray(data.recent) && data.recent.length) {
          hasItems = true;
          const sec = buildSuggestionSection("Recent Searches", async function () {
            await fetch("/api/search/history/clear", {
              method: "POST",
              headers: { "X-CSRFToken": getCsrfToken(), Accept: "application/json" },
            });
            dropdown.setAttribute("hidden", "");
            const row = document.getElementById("recentSearchesRow");
            if (row) row.remove();
            showToast("Search history cleared.");
          });
          data.recent.forEach(function (term) {
            const itemRow = document.createElement("div");
            itemRow.className = "ff-suggest-recent-row";
            const link = document.createElement("a");
            link.href = "/shop?q=" + encodeURIComponent(term);
            link.className = "ff-suggest-link";
            link.textContent = term;
            const rm = document.createElement("button");
            rm.type = "button";
            rm.className = "ff-suggest-remove";
            rm.setAttribute("aria-label", "Remove recent search");
            rm.textContent = "\u00d7";
            rm.addEventListener("click", async function (ev) {
              ev.preventDefault();
              ev.stopPropagation();
              await fetch("/api/search/history/remove", {
                method: "POST",
                headers: {
                  "Content-Type": "application/json",
                  "X-CSRFToken": getCsrfToken(),
                  Accept: "application/json",
                },
                body: JSON.stringify({ query: term }),
              });
              loadSuggestions("");
            });
            itemRow.appendChild(link);
            itemRow.appendChild(rm);
            sec.appendChild(itemRow);
          });
          dropdown.appendChild(sec);
        }

        if (queryText && Array.isArray(data.facets) && data.facets.length) {
          hasItems = true;
          const sec = buildSuggestionSection("Matching Categories, Materials & Brands");
          const chipsWrap = document.createElement("div");
          chipsWrap.className = "ff-suggest-facets";
          data.facets.forEach(function (f) {
            const chip = document.createElement("a");
            chip.className = "recent-search-chip";
            chip.href = "/shop?q=" + encodeURIComponent(f.value);
            chip.textContent = f.kind + ": " + f.value;
            chipsWrap.appendChild(chip);
          });
          sec.appendChild(chipsWrap);
          dropdown.appendChild(sec);
        }

        if (queryText && Array.isArray(data.products) && data.products.length) {
          hasItems = true;
          const sec = buildSuggestionSection("Matching Furniture");
          data.products.forEach(function (p) {
            const a = document.createElement("a");
            a.className = "ff-suggest-product";
            a.href = "/product/" + encodeURIComponent(p.slug);
            const img = document.createElement("img");
            img.src = p.image_url;
            img.alt = p.name;
            const info = document.createElement("div");
            info.className = "ff-suggest-info";
            const nm = document.createElement("strong");
            nm.textContent = p.name;
            const meta = document.createElement("span");
            meta.textContent = p.category + " \u00b7 " + p.material + " \u00b7 " + p.brand;
            info.appendChild(nm);
            info.appendChild(meta);
            const pr = document.createElement("strong");
            pr.className = "ff-suggest-price";
            pr.textContent = "\u20b9" + Number(p.price || 0).toLocaleString("en-IN");
            a.appendChild(img);
            a.appendChild(info);
            a.appendChild(pr);
            sec.appendChild(a);
          });
          dropdown.appendChild(sec);
        }

        if (hasItems) dropdown.removeAttribute("hidden");
        else dropdown.setAttribute("hidden", "");
      } catch (e) {
        // Silent fail: form submit still performs standard server search
      }
    }

    if (dropdown) {
      input.addEventListener("focus", function () {
        loadSuggestions(input.value.trim());
      });
      input.addEventListener("input", function () {
        syncClearButtons();
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(function () {
          loadSuggestions(input.value.trim());
        }, 180);
      });
      document.addEventListener("click", function (ev) {
        if (form && !form.contains(ev.target)) {
          dropdown.setAttribute("hidden", "");
        }
      });
    } else {
      input.addEventListener("input", syncClearButtons);
    }
  });
  syncClearButtons();

  const clearRecentBtn = document.getElementById("clearRecentSearchesBtn");
  if (clearRecentBtn) {
    clearRecentBtn.addEventListener("click", async function () {
      try {
        const res = await fetch("/api/search/history/clear", {
          method: "POST",
          headers: { "X-CSRFToken": getCsrfToken(), Accept: "application/json" },
        });
        if (res.ok) {
          const row = document.getElementById("recentSearchesRow");
          if (row) row.remove();
          showToast(msg("history_cleared", "Recent search history cleared."));
        }
      } catch (e) {
        showToast(msg("update_failed", "Unable to clear search history."));
      }
    });
  }

  // Checkout: Saved Address Switcher & Payment Method Live Order Summary
  const addrSelect = document.getElementById("selected_address_id");
  if (addrSelect) {
    addrSelect.addEventListener("change", function () {
      const opt = addrSelect.options[addrSelect.selectedIndex];
      const nameIn = document.getElementById("customer_name");
      const streetIn = document.getElementById("shipping_address");
      const cityIn = document.getElementById("city");
      const postalIn = document.getElementById("postal_code");
      if (!opt) return;
      if (opt.value === "new") {
        if (streetIn) streetIn.value = "";
        if (cityIn) cityIn.value = "";
        if (postalIn) postalIn.value = "";
      } else {
        if (nameIn && opt.dataset.name) nameIn.value = opt.dataset.name;
        if (streetIn && opt.dataset.street) streetIn.value = opt.dataset.street;
        if (cityIn && opt.dataset.city) cityIn.value = opt.dataset.city;
        if (postalIn && opt.dataset.postal) postalIn.value = opt.dataset.postal;
      }
    });
  }

  const paymentRadios = document.querySelectorAll('input[name="payment_method"]');
  const summaryPaymentEl = document.getElementById("summaryPaymentMethod");
  const sandboxGroup = document.getElementById("sandboxOutcomeGroup");
  function syncPaymentSelection() {
    let selectedVal = "";
    let selectedLabel = "";
    paymentRadios.forEach(function (radio) {
      const card = radio.closest(".payment-option-card");
      if (card) card.classList.toggle("is-selected", radio.checked);
      if (radio.checked) {
        selectedVal = radio.value;
        selectedLabel = radio.getAttribute("data-payment-label") || radio.value;
      }
    });
    if (summaryPaymentEl && selectedLabel) summaryPaymentEl.textContent = selectedLabel;
    if (sandboxGroup) {
      const isCod = selectedVal.toLowerCase().includes("cod") || selectedVal.toLowerCase().includes("cash on delivery");
      sandboxGroup.style.display = isCod ? "none" : "";
    }
  }
  if (paymentRadios.length) {
    paymentRadios.forEach(function (radio) {
      radio.addEventListener("change", syncPaymentSelection);
    });
    syncPaymentSelection();
  }

  // Prevent accidental double-click checkout submission on client
  const checkoutForm = document.getElementById("checkoutForm");
  const placeOrderBtn = document.getElementById("placeOrderBtn");
  if (checkoutForm && placeOrderBtn) {
    checkoutForm.addEventListener("submit", function () {
      placeOrderBtn.disabled = true;
      placeOrderBtn.style.opacity = "0.75";
    });
  }

  // Order Cancellation Inline Toggle & Confirmation Prompt
  document.querySelectorAll("[data-toggle-cancel]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const panel = document.getElementById(btn.getAttribute("data-toggle-cancel"));
      if (!panel) return;
      if (panel.hasAttribute("hidden")) panel.removeAttribute("hidden");
      else panel.setAttribute("hidden", "");
    });
  });

  document.querySelectorAll("[data-confirm-cancel-form]").forEach(function (form) {
    form.addEventListener("submit", function (ev) {
      const ord = form.getAttribute("data-confirm-cancel-form") || "";
      const promptTpl = msg(
        "cancel_confirm_prompt",
        "Are you sure you want to cancel order? This action will mark the order as Cancelled."
      );
      const ok = window.confirm(ord ? ord + " — " + promptTpl : promptTpl);
      if (!ok) ev.preventDefault();
    });
  });

  // First-Visit Splash Screen -> Language Selection Flow & Preference Memory
  function syncLanguageCardHighlight(container) {
    container.querySelectorAll(".lang-select-card input[name='language']").forEach(function (radio) {
      const card = radio.closest(".lang-select-card");
      if (card) card.classList.toggle("is-selected", radio.checked);
    });
  }

  document.querySelectorAll("[data-lang-select-form]").forEach(function (form) {
    syncLanguageCardHighlight(form);
    form.querySelectorAll("input[name='language']").forEach(function (radio) {
      radio.addEventListener("change", function () {
        syncLanguageCardHighlight(form);
      });
    });
    form.addEventListener("submit", function () {
      const checked = form.querySelector("input[name='language']:checked") || form.querySelector("select[name='language']");
      if (checked && checked.value) {
        try {
          localStorage.setItem("ff_lang_chosen", checked.value);
        } catch (e) {}
      }
    });
  });

  const welcomeSplashStage = document.getElementById("welcomeSplashStage");
  const welcomeLangStage = document.getElementById("welcomeLangStage");
  const skipSplashBtn = document.getElementById("skipSplashBtn");
  if (welcomeSplashStage && welcomeLangStage) {
    welcomeLangStage.classList.add("is-hidden");
    const revealWelcomeLang = function () {
      welcomeSplashStage.classList.add("is-hidden");
      welcomeLangStage.classList.remove("is-hidden");
    };
    const tmr = setTimeout(revealWelcomeLang, 1100);
    if (skipSplashBtn) {
      skipSplashBtn.addEventListener("click", function () {
        clearTimeout(tmr);
        revealWelcomeLang();
      });
    }
  }

  const firstVisitGate = document.getElementById("firstVisitGate");
  const gateSplashStage = document.getElementById("gateSplashStage");
  const gateLangStage = document.getElementById("gateLangStage");
  if (firstVisitGate && gateSplashStage && gateLangStage) {
    let savedLocal = "";
    try {
      savedLocal = localStorage.getItem("ff_lang_chosen") || "";
    } catch (e) {}
    const serverChosen = document.body.getAttribute("data-lang-chosen") === "1";
    const hasCookie = document.cookie.includes("ff_lang=");
    if (savedLocal || serverChosen || hasCookie) {
      if (!savedLocal) {
        try {
          localStorage.setItem("ff_lang_chosen", document.body.getAttribute("data-active-lang") || "en");
        } catch (e) {}
      }
    } else {
      firstVisitGate.removeAttribute("hidden");
      setTimeout(function () {
        gateSplashStage.classList.add("is-hidden");
        gateLangStage.classList.remove("is-hidden");
      }, 1150);
    }
  }

  // Camera Search Modal (File Upload + Live Device Camera)
  const cameraModal = document.getElementById("cameraSearchModal");
  const closeCameraModalBtn = document.getElementById("closeCameraModalBtn");
  const cameraFileInput = document.getElementById("cameraFileInput");
  const cameraCatHint = document.getElementById("cameraCategoryHint");
  const cameraStatusMsg = document.getElementById("cameraStatusMsg");
  const cameraResultsGrid = document.getElementById("cameraResultsGrid");
  const startLiveCameraBtn = document.getElementById("startLiveCameraBtn");
  const stopLiveCameraBtn = document.getElementById("stopLiveCameraBtn");
  const captureCameraFrameBtn = document.getElementById("captureCameraFrameBtn");
  const liveCameraBox = document.getElementById("liveCameraBox");
  const liveCameraVideo = document.getElementById("liveCameraVideo");
  let activeMediaStream = null;

  function stopCameraStream() {
    if (activeMediaStream) {
      activeMediaStream.getTracks().forEach(function (track) {
        track.stop();
      });
      activeMediaStream = null;
    }
    if (liveCameraVideo) liveCameraVideo.srcObject = null;
    if (liveCameraBox) liveCameraBox.setAttribute("hidden", "");
  }

  function showCameraStatus(msg, isError) {
    if (!cameraStatusMsg) return;
    cameraStatusMsg.textContent = msg;
    cameraStatusMsg.style.borderColor = isError ? "#E7C8C2" : "#c6d5c9";
    cameraStatusMsg.style.background = isError ? "#FFF5F3" : "var(--sage-soft)";
    cameraStatusMsg.style.color = isError ? "#7A271A" : "#29412F";
    cameraStatusMsg.removeAttribute("hidden");
  }

  async function sampleBlobRgb(blob) {
    return new Promise(function (resolve) {
      const url = URL.createObjectURL(blob);
      const img = new Image();
      img.onload = function () {
        try {
          const canvas = document.createElement("canvas");
          canvas.width = 24;
          canvas.height = 24;
          const ctx = canvas.getContext("2d");
          if (!ctx) return resolve("");
          ctx.drawImage(img, 0, 0, 24, 24);
          const d = ctx.getImageData(0, 0, 24, 24).data;
          let r = 0, g = 0, b = 0, cnt = 0;
          for (let i = 0; i < d.length; i += 4) {
            r += d[i];
            g += d[i + 1];
            b += d[i + 2];
            cnt += 1;
          }
          URL.revokeObjectURL(url);
          if (!cnt) return resolve("");
          resolve([Math.round(r / cnt), Math.round(g / cnt), Math.round(b / cnt)].join(","));
        } catch (err) {
          URL.revokeObjectURL(url);
          resolve("");
        }
      };
      img.onerror = function () {
        URL.revokeObjectURL(url);
        resolve("");
      };
      img.src = url;
    });
  }

  function renderCameraResults(data) {
    if (!cameraResultsGrid) return;
    cameraResultsGrid.innerHTML = "";
    const products = Array.isArray(data.products) ? data.products : [];
    if (!products.length) {
      showCameraStatus("No visually matching furniture pieces found. Try choosing a category filter above.", true);
      return;
    }
    showCameraStatus(
      "Detected palette: " + (data.detected_tone || "Neutral") + " · Found " + products.length + " visually matching furniture pieces.",
      false
    );
    products.forEach(function (p) {
      const card = document.createElement("a");
      card.className = "camera-result-item";
      card.href = "/product/" + encodeURIComponent(p.slug);
      const img = document.createElement("img");
      img.src = p.image_url;
      img.alt = p.name;
      const body = document.createElement("div");
      body.className = "camera-result-body";
      const title = document.createElement("strong");
      title.textContent = p.name;
      const meta = document.createElement("span");
      meta.textContent = p.category + " · " + p.wood_type + " (" + p.similarity_score + "% match)";
      const price = document.createElement("strong");
      price.style.color = "var(--accent)";
      price.textContent = p.price_formatted || ("₹" + Number(p.price || 0).toLocaleString("en-IN"));
      body.appendChild(title);
      body.appendChild(meta);
      body.appendChild(price);
      card.appendChild(img);
      card.appendChild(body);
      cameraResultsGrid.appendChild(card);
    });
  }

  async function runVisualSearch(fileBlob, filename) {
    if (!fileBlob) return;
    showCameraStatus("Analyzing furniture photo against FurnishFusion catalog...", false);
    const rgbHint = await sampleBlobRgb(fileBlob);
    const formData = new FormData();
    formData.append("image", fileBlob, filename || "camera-capture.jpg");
    formData.append("client_rgb_hint", rgbHint);
    if (cameraCatHint && cameraCatHint.value) {
      formData.append("category", cameraCatHint.value);
    }
    try {
      const res = await fetch("/api/search/visual", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          "X-Requested-With": "XMLHttpRequest",
          Accept: "application/json",
        },
        body: formData,
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showCameraStatus(data.error || "Could not process uploaded furniture photo.", true);
        return;
      }
      renderCameraResults(data);
    } catch (err) {
      showCameraStatus("Unable to reach visual search service. Please verify your file and try again.", true);
    }
  }

  document.querySelectorAll("[data-camera-search-open]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (!cameraModal) return;
      cameraModal.removeAttribute("hidden");
    });
  });

  if (closeCameraModalBtn && cameraModal) {
    closeCameraModalBtn.addEventListener("click", function () {
      stopCameraStream();
      cameraModal.setAttribute("hidden", "");
    });
    cameraModal.addEventListener("click", function (ev) {
      if (ev.target === cameraModal) {
        stopCameraStream();
        cameraModal.setAttribute("hidden", "");
      }
    });
  }

  if (cameraFileInput) {
    cameraFileInput.addEventListener("change", function () {
      const f = cameraFileInput.files && cameraFileInput.files[0];
      if (!f) return;
      runVisualSearch(f, f.name);
    });
  }

  if (startLiveCameraBtn && liveCameraBox && liveCameraVideo) {
    startLiveCameraBtn.addEventListener("click", async function () {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        showCameraStatus("Live device camera is unavailable in this browser. Please use 'Upload Furniture Photo'.", true);
        return;
      }
      try {
        activeMediaStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "environment" },
        });
        liveCameraVideo.srcObject = activeMediaStream;
        liveCameraBox.removeAttribute("hidden");
        showCameraStatus("Camera active — frame the furniture piece and click 'Capture Photo & Search'.", false);
      } catch (err) {
        showCameraStatus(
          "Camera permission was denied or no camera was detected. You can upload a photo from your device instead.",
          true
        );
      }
    });
  }

  if (stopLiveCameraBtn) {
    stopLiveCameraBtn.addEventListener("click", stopCameraStream);
  }

  if (captureCameraFrameBtn && liveCameraVideo) {
    captureCameraFrameBtn.addEventListener("click", function () {
      if (!liveCameraVideo.videoWidth) return;
      const canvas = document.createElement("canvas");
      canvas.width = liveCameraVideo.videoWidth;
      canvas.height = liveCameraVideo.videoHeight;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(liveCameraVideo, 0, 0, canvas.width, canvas.height);
      canvas.toBlob(function (blob) {
        stopCameraStream();
        if (blob) runVisualSearch(blob, "camera-frame.jpg");
      }, "image/jpeg", 0.9);
    });
  }

  // Instant Header Language Switcher
  document.querySelectorAll("[data-auto-lang-form]").forEach(function (form) {
    const sel = form.querySelector("select[name='language']");
    if (sel) {
      sel.addEventListener("change", function () {
        try {
          localStorage.setItem("ff_lang_chosen", sel.value);
        } catch (e) {}
        form.submit();
      });
    }
  });

  // Voice Search icon inside Hero & Shop Search Bars (direct SpeechRecognition without extra homepage box)
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  let activeRecognition = null;

  const speechLocaleMap = {
    en: "en-IN",
    te: "te-IN",
    hi: "hi-IN",
    ta: "ta-IN",
    kn: "kn-IN",
    ml: "ml-IN",
  };

  async function executeVoiceTranscript(transcript, targetInput) {
    if (!transcript) return;
    if (targetInput) {
      targetInput.value = transcript;
      syncClearButtons();
    }
    try {
      const res = await fetch("/api/search/voice?transcript=" + encodeURIComponent(transcript), {
        headers: { Accept: "application/json" },
      });
      const data = await res.json();
      if (res.ok && data.ok && data.redirect_url) {
        window.location.href = data.redirect_url;
        return;
      }
    } catch (e) {}
    if (targetInput && targetInput.form) {
      targetInput.form.submit();
    }
  }

  document.querySelectorAll("[data-voice-search-btn]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const form = btn.closest("form");
      const targetInput = form ? form.querySelector("[data-ff-search-input]") : document.getElementById("heroSearchInput");

      if (activeRecognition) {
        activeRecognition.stop();
        return;
      }

      if (!SpeechRec) {
        showToast(msg("voice_unsupported", "Voice input is not supported in this browser."));
        return;
      }

      const activeLang = document.body.getAttribute("data-active-lang") || "en";
      const rec = new SpeechRec();
      rec.lang = speechLocaleMap[activeLang] || "en-IN";
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      activeRecognition = rec;
      btn.classList.add("is-listening");
      showToast(msg("voice_listening", "Listening... Speak your furniture search."));

      let finalTranscript = "";
      rec.onresult = function (event) {
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const text = event.results[i][0].transcript;
          if (event.results[i].isFinal) finalTranscript += text + " ";
          else interim += text;
        }
        const previewText = (finalTranscript + interim).trim();
        if (targetInput && previewText) {
          targetInput.value = previewText;
          syncClearButtons();
        }
      };

      rec.onerror = function (ev) {
        btn.classList.remove("is-listening");
        activeRecognition = null;
        if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
          showToast(msg("voice_denied", "Microphone permission denied. Please allow microphone access."));
        } else {
          showToast(msg("voice_no_speech", "Could not detect speech. Please try again."));
        }
      };

      rec.onend = function () {
        btn.classList.remove("is-listening");
        activeRecognition = null;
        const clean = finalTranscript.trim();
        if (clean) {
          executeVoiceTranscript(clean, targetInput);
        }
      };

      try {
        rec.start();
      } catch (e) {
        btn.classList.remove("is-listening");
        activeRecognition = null;
        showToast(msg("voice_denied", "Could not start voice search."));
      }
    });
  });
})();
