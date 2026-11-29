/*
  Digitaldreamer_Admin business configuration
  Replace the placeholder values before publishing.
*/
const BUSINESS = {
  whatsapp: "2349073073873", // Replace with your WhatsApp number, country code included, digits only.
  email: "",
  phoneDisplay: "09073073873",
  location: "Campus / office address to be confirmed"
};

document.addEventListener("DOMContentLoaded", () => {
  const menuToggle = document.getElementById("menuToggle");
  const mainNav = document.getElementById("mainNav");

  menuToggle?.addEventListener("click", () => {
    const isOpen = mainNav.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
    menuToggle.setAttribute("aria-label", isOpen ? "Close navigation" : "Open navigation");
  });

  mainNav?.querySelectorAll("a").forEach(link => {
    link.addEventListener("click", () => {
      mainNav.classList.remove("open");
      menuToggle?.setAttribute("aria-expanded", "false");
      menuToggle?.setAttribute("aria-label", "Open navigation");
    });
  });

  document.getElementById("year").textContent = new Date().getFullYear();

  document.querySelectorAll("[data-phone-display]").forEach(el => {
    el.textContent = BUSINESS.phoneDisplay;
  });
  document.querySelectorAll("[data-email-display]").forEach(el => {
    el.textContent = BUSINESS.email || "Business email to be added";
  });
  document.querySelectorAll("[data-location-display]").forEach(el => {
    el.textContent = BUSINESS.location;
  });

  const waNumber = BUSINESS.whatsapp.replace(/\D/g, "");
  const waBase = `https://wa.me/${waNumber}`;
  const floatingWhatsApp = document.getElementById("floatingWhatsApp");
  floatingWhatsApp?.setAttribute("href", `${waBase}?text=${encodeURIComponent("Hello Digitaldreamer_Admin, I would like to make an enquiry.")}`);
  floatingWhatsApp?.setAttribute("target", "_blank");
  floatingWhatsApp?.setAttribute("rel", "noopener");

  const cards = [...document.querySelectorAll(".product-card")];
  const filterButtons = [...document.querySelectorAll(".filter-btn")];
  const searchInput = document.getElementById("productSearch");
  const emptyState = document.getElementById("emptyState");
  let activeFilter = "all";

  function updateProducts() {
    const query = (searchInput?.value || "").trim().toLowerCase();
    let visibleCount = 0;

    cards.forEach(card => {
      const categoryMatches = activeFilter === "all" || card.dataset.category === activeFilter;
      const searchMatches = (card.dataset.name || "").toLowerCase().includes(query);
      const isVisible = categoryMatches && searchMatches;
      card.hidden = !isVisible;
      if (isVisible) visibleCount++;
    });

    if (emptyState) emptyState.hidden = visibleCount !== 0;
  }

  filterButtons.forEach(button => {
    button.addEventListener("click", () => {
      activeFilter = button.dataset.filter || "all";
      filterButtons.forEach(item => item.classList.toggle("active", item === button));
      updateProducts();
    });
  });
  searchInput?.addEventListener("input", updateProducts);

  document.querySelectorAll(".order-btn").forEach(button => {
    button.addEventListener("click", () => {
      const product = button.dataset.product || "a product";
      const message = `Hello Digitaldreamer_Admin, please share the current price and availability for: ${product}.`;
      window.open(`${waBase}?text=${encodeURIComponent(message)}`, "_blank", "noopener");
    });
  });

  document.querySelectorAll("[data-inquiry]").forEach(link => {
    link.addEventListener("click", () => {
      const category = link.dataset.inquiry;
      const select = document.querySelector("#contactForm select[name='category']");
      if (select) select.value = category;
    });
  });

  const contactForm = document.getElementById("contactForm");
  const formError = document.getElementById("formError");

  contactForm?.addEventListener("submit", event => {
    event.preventDefault();

    if (!contactForm.checkValidity()) {
      contactForm.reportValidity();
      if (formError) {
        formError.textContent = "Please complete all required fields with valid information.";
        formError.classList.remove("success");
      }
      return;
    }

    const data = new FormData(contactForm);
    const reference = `DDI-${Date.now().toString().slice(-8)}`;
    if (formError) {
      formError.textContent = `Reference ${reference} prepared. Please review and send the WhatsApp message.`;
      formError.classList.add("success");
    }
    const message = [
      "Hello Digitaldreamer_Admin, I have an enquiry.",
      `Reference: ${reference}`,
      `Name: ${data.get("name")}`,
      `Email: ${data.get("email")}`,
      `Phone: ${data.get("phone")}`,
      `Enquiry: ${data.get("category")}`,
      `Message: ${data.get("message")}`
    ].join("\n");

    window.open(`${waBase}?text=${encodeURIComponent(message)}`, "_blank", "noopener");
  });

  document.querySelectorAll("img").forEach(image => {
    image.addEventListener("error", () => {
      image.classList.add("image-fallback");
      image.removeAttribute("src");
    });
  });

  const revealItems = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add("visible");
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12 });
    revealItems.forEach(item => observer.observe(item));
  } else {
    revealItems.forEach(item => item.classList.add("visible"));
  }
});
