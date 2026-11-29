const portalRole = document.body.dataset.portal;
const expectedRole = portalRole === "customer" ? "customer" : "student";
const apiOrigin = `${window.location.protocol}//${window.location.hostname}:8000`;
const apiRoot = `${apiOrigin}/api/v1`;
let csrfToken = "";
let currentUser = null;
let enquiryRecords = [];
let quotationRecords = [];
let siwesRecords = [];
let lessonProgressRecords = [];
let studentEnrolments = [];
let courseProgressRecords = [];

function readJson(response) {
  return response.json().catch(() => ({}));
}

function errorMessage(data, fallback) {
  if (typeof data.detail === "string") return data.detail;
  for (const [field, errors] of Object.entries(data)) {
    const value = Array.isArray(errors) ? errors.join(" ") : String(errors);
    if (value) return `${field}: ${value}`;
  }
  return fallback;
}

async function fetchCsrfToken() {
  const response = await fetch(`${apiRoot}/auth/csrf/`, {
    credentials: "include",
    headers: { Accept: "application/json" }
  });
  const data = await readJson(response);
  if (!response.ok || !data.csrfToken) {
    const error = new Error("Unable to initialize secure requests.");
    error.status = response.status;
    throw error;
  }
  csrfToken = data.csrfToken;
  return csrfToken;
}

async function apiRequest(path, { method = "GET", body } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (["POST", "PATCH", "PUT", "DELETE"].includes(method)) {
    if (!csrfToken) await fetchCsrfToken();
    headers["X-CSRFToken"] = csrfToken;
  }

  const response = await fetch(`${apiRoot}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await readJson(response);
  if (response.status === 401 || response.status === 403) {
    const error = new Error("Your session has ended or no longer has access.");
    error.status = response.status;
    throw error;
  }
  if (!response.ok) {
    const error = new Error(errorMessage(data, "The request could not be completed."));
    error.status = response.status;
    throw error;
  }
  return data;
}

async function apiList(path) {
  let page = await apiRequest(path);
  if (Array.isArray(page)) return page;
  if (!Array.isArray(page.results)) {
    throw new Error("The service returned an invalid list response.");
  }

  const results = [...page.results];
  const apiBase = new URL(apiRoot);
  const visited = new Set();
  while (page.next) {
    const nextUrl = new URL(page.next, `${apiRoot}${path}`);
    const apiPrefix = `${apiBase.pathname}/`;
    if (nextUrl.origin !== apiBase.origin || !nextUrl.pathname.startsWith(apiPrefix)) {
      throw new Error("The service returned an invalid pagination link.");
    }
    if (visited.has(nextUrl.href)) {
      throw new Error("The service returned a repeated pagination link.");
    }
    visited.add(nextUrl.href);
    const nextPath = `${nextUrl.pathname.slice(apiBase.pathname.length)}${nextUrl.search}`;
    page = await apiRequest(nextPath);
    if (!Array.isArray(page.results)) {
      throw new Error("The service returned an invalid list response.");
    }
    results.push(...page.results);
  }
  return results;
}

function showPageAlert(message, success = false) {
  const alert = document.getElementById("pageAlert");
  alert.textContent = message;
  alert.classList.toggle("success", success);
  alert.hidden = !message;
}

function showInlineMessage(id, message, success = false) {
  const element = document.getElementById(id);
  element.textContent = message;
  element.classList.toggle("success", success);
}

function handleRequestError(error, messageId) {
  if (error.status === 401 || error.status === 403) {
    window.location.replace("login.html?expired=1");
    return;
  }
  showInlineMessage(
    messageId,
    error.status >= 500
      ? "The service is temporarily unavailable. Please try again."
      : error.message
  );
}

function displayDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric"
  }).format(date);
}

function statusText(status) {
  const labels = {
    new: "New",
    reviewing: "Under review",
    quoted: "Quoted",
    accepted: "Accepted",
    declined: "Declined",
    closed: "Closed",
    submitted: "Submitted",
    under_review: "Under review",
    awaiting_information: "Awaiting information",
    approved: "Approved",
    rejected: "Rejected",
    scheduled: "Scheduled",
    cancelled: "Cancelled",
    placement_assigned: "Placement assigned",
    in_progress: "In progress",
    completed: "Completed",
    withdrawn: "Withdrawn",
    pending: "Pending"
  };
  return labels[status] || "Status unavailable";
}

function statusClass(status) {
  const allowed = new Set([
    "new", "reviewing", "quoted", "accepted", "declined",
    "closed", "submitted", "under_review", "awaiting_information",
    "approved", "rejected", "scheduled", "cancelled", "placement_assigned", "in_progress",
    "completed", "withdrawn", "pending"
  ]);
  return allowed.has(status) ? `status-${status}` : "status-neutral";
}

function addCell(row, value) {
  const cell = document.createElement("td");
  cell.textContent = value || "—";
  row.append(cell);
  return cell;
}

function addStatusCell(row, status) {
  const cell = document.createElement("td");
  const badge = document.createElement("span");
  badge.className = `status-pill ${statusClass(status)}`;
  badge.textContent = statusText(status);
  cell.append(badge);
  row.append(cell);
}

function showRows(tableBody, emptyElement, rows, kind) {
  tableBody.replaceChildren();
  emptyElement.hidden = rows.length > 0;
  if (!rows.length) return;

  rows.forEach((record, index) => {
    const row = document.createElement("tr");
    addCell(row, record.reference);
    addCell(row, record.service || record.institution || record.category);
    addStatusCell(row, record.status);
    addCell(row, displayDate(record.updated_at || record.submitted_at || record.created_at));
    if (kind) {
      const actionCell = document.createElement("td");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "table-link";
      button.dataset.detailKind = kind;
      button.dataset.detailIndex = String(index);
      button.textContent = "Details";
      actionCell.append(button);
      row.append(actionCell);
    }
    tableBody.append(row);
  });

}

function showRecentRows(tableBody, emptyElement, rows) {
  tableBody.replaceChildren();
  emptyElement.hidden = rows.length > 0;
  rows.forEach(record => {
    const row = document.createElement("tr");
    addCell(row, record.reference);
    addCell(row, record.service || record.institution || "—");
    addStatusCell(row, record.status);
    addCell(row, displayDate(record.updated_at || record.submitted_at || record.created_at));
    tableBody.append(row);
  });
}

function createDetail(title, entries) {
  const dialog = document.getElementById("recordDialog");
  if (!dialog) return;
  document.getElementById("dialogTitle").textContent = title;
  const details = document.getElementById("dialogDetails");
  details.replaceChildren();
  entries.forEach(([label, value]) => {
    const wrapper = document.createElement("div");
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value || "—";
    wrapper.append(term, description);
    details.append(wrapper);
  });
  dialog.showModal();
}

function setWelcome(user) {
  const name = [user.first_name, user.last_name].filter(Boolean).join(" ") || user.username;
  document.getElementById("welcomeName").textContent = name.split(" ")[0];
  document.getElementById("sidebarName").textContent = name;
  document.getElementById("topbarUser").textContent = name;
  document.getElementById("sidebarInitials").textContent = name.slice(0, 1).toUpperCase();
}

function setAccountStatus(status) {
  const element = document.getElementById("accountStatus");
  element.textContent = status === "active" ? "Account active" : "Account inactive";
  element.className = `status-badge ${status === "active" ? "status-active" : "status-declined"}`;
}

function setFormValues(form, values) {
  Object.entries(values || {}).forEach(([name, value]) => {
    if (form.elements[name]) form.elements[name].value = value ?? "";
  });
}

function setupNavigation() {
  const sidebar = document.getElementById("portalSidebar");
  const toggle = document.getElementById("mobileNavToggle");
  const backdrop = document.getElementById("sidebarBackdrop");
  const closeMenu = () => {
    sidebar.classList.remove("is-open");
    backdrop.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", "Open navigation");
  };

  toggle.addEventListener("click", () => {
    const isOpen = sidebar.classList.toggle("is-open");
    backdrop.hidden = !isOpen;
    toggle.setAttribute("aria-expanded", String(isOpen));
    toggle.setAttribute("aria-label", isOpen ? "Close navigation" : "Open navigation");
  });
  backdrop.addEventListener("click", closeMenu);

  const showView = name => {
    document.querySelectorAll(".portal-view").forEach(section => {
      const active = section.id === `view-${name}`;
      section.hidden = !active;
      section.classList.toggle("is-visible", active);
    });
    document.querySelectorAll(".portal-nav-link").forEach(button => {
      const active = button.dataset.view === name;
      button.classList.toggle("is-active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    closeMenu();
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  document.querySelectorAll("[data-view], [data-open-view]").forEach(button => {
    button.addEventListener("click", () => {
      showView(button.dataset.view || button.dataset.openView);
    });
  });
}

function setupDetails() {
  document.getElementById("closeDialog")?.addEventListener("click", () => {
    document.getElementById("recordDialog").close();
  });
  document.getElementById("recordDialog")?.addEventListener("click", event => {
    if (event.target === event.currentTarget) event.currentTarget.close();
  });
  document.addEventListener("click", event => {
    const button = event.target.closest("[data-detail-kind]");
    if (!button) return;
    const index = Number(button.dataset.detailIndex);
    const kind = button.dataset.detailKind;
    const record = kind === "quotation"
      ? quotationRecords[index]
      : kind === "siwes"
        ? siwesRecords[index]
        : enquiryRecords[index];
    if (!record) return;
    const entries = kind === "siwes"
      ? [
          ["Institution", record.institution],
          ["Department", record.department],
          ["Course of study", record.course_of_study],
          ["Duration", `${record.duration_months} months`],
          ["Dates", `${displayDate(record.start_date)} – ${displayDate(record.end_date)}`],
          ["Status", statusText(record.status)],
          ["Information requested", record.information_requested],
          ["Placement", record.placement
            ? `${record.placement.organization} — ${record.placement.role_title}`
            : "No placement assigned"],
          ["Placement location", record.placement?.location],
          ["Placement dates", record.placement
            ? `${displayDate(record.placement.start_date)} – ${displayDate(record.placement.end_date)}`
            : ""],
          ["Supervisor", record.placement?.supervisor
            ? `${record.placement.supervisor.name}${record.placement.supervisor.email ? ` (${record.placement.supervisor.email})` : ""}`
            : ""],
          ["Visible progress updates", (record.placement?.progress_updates || [])
            .map(update => update.update_text)
            .join("\n")]
        ]
      : [
          ["Subject", record.service],
          ["Category", record.category],
          ["Status", statusText(record.status)],
          ["Request date", displayDate(record.created_at)],
          ["Message", record.requirements]
        ];
    createDetail(record.reference, entries);
  });
}

function fillProfileForm(profileData) {
  const form = document.getElementById("profileForm");
  setFormValues(form, {
    ...profileData.user,
    ...(profileData.profile || {})
  });
  const enquiryPhone = document.querySelector("#enquiryForm [name='phone']");
  if (enquiryPhone && profileData.profile?.phone) {
    enquiryPhone.value = profileData.profile.phone;
  }
}

function humanize(value) {
  return String(value || "")
    .replaceAll("_", " ")
    .replace(/\b\w/g, character => character.toUpperCase());
}

function showPortalError(error) {
  if (error.status === 401 || error.status === 403) {
    window.location.replace("login.html?expired=1");
    return;
  }
  showPageAlert(
    error.status >= 500
      ? "The service is temporarily unavailable. Please try again."
      : error.message
  );
}

function createTextElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = text || "";
  return element;
}

function renderProgrammes(programmes) {
  const container = document.getElementById("programmeCards");
  container.replaceChildren();
  document.getElementById("programmeEmpty").hidden = programmes.length > 0;
  programmes.forEach(programme => {
    const card = createTextElement("article", "training-card", "");
    card.append(createTextElement("h3", "", programme.title));
    card.append(createTextElement("p", "", programme.description));
    const metadata = createTextElement("div", "training-card-meta", "");
    [
      humanize(programme.category),
      programme.duration,
      humanize(programme.delivery_method),
      programme.fee === null ? "" : `${programme.fee_currency} ${programme.fee}`,
      programme.available_start_date
        ? `Starts ${displayDate(programme.available_start_date)}`
        : ""
    ].filter(Boolean).forEach(item => metadata.append(createTextElement("span", "", item)));
    card.append(metadata);
    container.append(card);
  });
}

function renderAvailableCourses(courses) {
  const container = document.getElementById("availableCourseCards");
  container.replaceChildren();
  document.getElementById("availableCourseEmpty").hidden = courses.length > 0;
  const enrolmentsByCourse = new Map(
    studentEnrolments.map(enrolment => [enrolment.course_slug, enrolment])
  );

  courses.forEach(course => {
    const existing = enrolmentsByCourse.get(course.slug);
    const hasCourseAccess = existing
      && ["approved", "active", "completed"].includes(existing.status);
    const card = createTextElement("article", "training-card", "");
    card.append(createTextElement("h3", "", course.title));
    card.append(createTextElement("p", "", course.description));
    const metadata = createTextElement("div", "training-card-meta", "");
    [
      course.programme_title,
      humanize(course.level),
      `${course.duration_hours} hours`,
      ...(course.instructors || []).map(instructor => instructor.name)
    ].filter(Boolean).forEach(item => metadata.append(createTextElement("span", "", item)));
    card.append(metadata);

    const actions = createTextElement("div", "training-card-actions", "");
    const status = createTextElement(
      "span",
      existing ? `status-pill ${statusClass(existing.status)}` : "",
      existing ? statusText(existing.status) : "Request enrolment"
    );
    actions.append(status);
    const button = createTextElement(
      "button",
      "primary-button",
      hasCourseAccess ? "Open course" : existing ? "Request recorded" : "Request enrolment"
    );
    button.type = "button";
    button.disabled = Boolean(existing);
    if (hasCourseAccess) {
      button.disabled = false;
      button.textContent = "Open course";
      button.addEventListener("click", () => openCourseMaterials(course.slug));
    } else if (!existing) {
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          await apiRequest("/training/enrolments/", {
            method: "POST",
            body: { course: course.slug }
          });
          showPageAlert("Your enrolment request was submitted for review.", true);
          await loadStudentPortal();
        } catch (error) {
          showPortalError(error);
          button.disabled = false;
        }
      });
    }
    actions.append(button);
    card.append(actions);
    container.append(card);
  });
}

function renderMyCourses() {
  const tableBody = document.getElementById("myCourseRows");
  tableBody.replaceChildren();
  document.getElementById("myCoursesEmpty").hidden = studentEnrolments.length > 0;
  studentEnrolments.forEach(enrolment => {
    const row = document.createElement("tr");
    addCell(row, enrolment.course_title);
    addCell(row, enrolment.programme_title);
    addStatusCell(row, enrolment.status);
    addCell(row, displayDate(enrolment.requested_at));
    const actionCell = document.createElement("td");
    if (["approved", "active", "completed"].includes(enrolment.status)) {
      const button = createTextElement("button", "table-link", "Open course");
      button.type = "button";
      button.addEventListener("click", () => openCourseMaterials(enrolment.course_slug));
      actionCell.append(button);
    } else {
      actionCell.textContent = "—";
    }
    row.append(actionCell);
    tableBody.append(row);
  });
}

function renderSchedule(schedules) {
  const tableBody = document.getElementById("scheduleRows");
  tableBody.replaceChildren();
  document.getElementById("scheduleEmpty").hidden = schedules.length > 0;
  schedules.forEach(schedule => {
    const row = document.createElement("tr");
    addCell(row, displayDate(schedule.date));
    addCell(row, `${String(schedule.start_time).slice(0, 5)}–${String(schedule.end_time).slice(0, 5)}`);
    addCell(row, schedule.course_title);
    addCell(row, schedule.instructor_name);
    const locationCell = document.createElement("td");
    if (schedule.meeting_url) {
      const link = createTextElement("a", "table-link", schedule.location || "Join session");
      link.href = schedule.meeting_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      locationCell.append(link);
    } else {
      locationCell.textContent = schedule.location || "—";
    }
    row.append(locationCell);
    addStatusCell(row, schedule.status);
    tableBody.append(row);
  });
}

function renderAttendance(records) {
  const tableBody = document.getElementById("attendanceRows");
  tableBody.replaceChildren();
  document.getElementById("attendanceEmpty").hidden = records.length > 0;
  records.forEach(record => {
    const row = document.createElement("tr");
    addCell(row, displayDate(record.schedule_date));
    addCell(row, record.course_title);
    addCell(row, humanize(record.status));
    addCell(row, displayDate(record.updated_at || record.created_at));
    tableBody.append(row);
  });
}

function renderProgress(records) {
  const container = document.getElementById("progressCards");
  container.replaceChildren();
  document.getElementById("progressEmpty").hidden = records.length > 0;
  records.forEach(record => {
    const card = createTextElement("article", "progress-card", "");
    card.append(createTextElement("h3", "", record.course_title));
    card.append(createTextElement(
      "span",
      `status-pill ${statusClass(record.enrolment_status)}`,
      statusText(record.enrolment_status)
    ));

    if (record.lesson_progress_available) {
      const label = createTextElement(
        "div",
        "progress-item",
        `Lessons completed: ${record.lessons_completed} of ${record.lessons_total}`
      );
      const percentage = createTextElement("strong", "", `${record.lesson_completion_percentage}%`);
      label.append(percentage);
      card.append(label);
      const meter = document.createElement("progress");
      meter.className = "progress-meter";
      meter.max = 100;
      meter.value = record.lesson_completion_percentage;
      meter.setAttribute("aria-label", `${record.course_title} lesson completion`);
      card.append(meter);
    } else {
      card.append(createTextElement("p", "progress-item", "No lesson progress has been recorded."));
    }

    if (record.attendance_available) {
      const attendance = createTextElement("div", "progress-item", "Attendance recorded");
      attendance.append(createTextElement("strong", "", `${record.attendance_percentage}%`));
      card.append(attendance);
    }
    container.append(card);
  });
}

function renderCourseContent(content, enrolment) {
  const container = document.getElementById("courseContent");
  container.replaceChildren();
  const modules = content.modules || [];
  const lessons = modules.flatMap(module => module.lessons || []);
  const completedLessons = new Set(
    lessonProgressRecords
      .filter(progress => progress.course_title === content.title && progress.status === "completed")
      .map(progress => progress.lesson)
  );
  if (!modules.length || !lessons.length) {
    container.append(createTextElement(
      "p",
      "empty-message",
      "No published learning materials are available for this course yet."
    ));
    return;
  }

  modules.forEach(module => {
    const moduleCard = createTextElement("section", "module-card", "");
    moduleCard.append(createTextElement("h2", "", module.title));
    if (module.description) moduleCard.append(createTextElement("p", "", module.description));
    (module.lessons || []).forEach(lesson => {
      const lessonCard = createTextElement("article", "lesson-card", "");
      lessonCard.append(createTextElement("h3", "", lesson.title));
      if (lesson.text_content) lessonCard.append(createTextElement("p", "", lesson.text_content));
      if (lesson.practical_exercise) {
        lessonCard.append(createTextElement("p", "", `Exercise: ${lesson.practical_exercise}`));
      }

      const links = createTextElement("div", "lesson-links", "");
      if (lesson.document_url) {
        const documentLink = createTextElement("a", "", "Download lesson PDF");
        documentLink.href = lesson.document_url;
        documentLink.target = "_blank";
        documentLink.rel = "noopener noreferrer";
        links.append(documentLink);
      }
      if (lesson.resource_url) {
        const resourceLink = createTextElement("a", "", "Open learning resource");
        resourceLink.href = lesson.resource_url;
        resourceLink.target = "_blank";
        resourceLink.rel = "noopener noreferrer";
        links.append(resourceLink);
      }
      if (lesson.video_url) {
        const videoLink = createTextElement("a", "", "Watch course video");
        videoLink.href = lesson.video_url;
        videoLink.target = "_blank";
        videoLink.rel = "noopener noreferrer";
        links.append(videoLink);
      }
      if (links.childElementCount) lessonCard.append(links);

      if (["approved", "active"].includes(enrolment.status)) {
        const complete = completedLessons.has(lesson.id);
        const button = createTextElement(
          "button",
          "lesson-progress-button",
          complete ? "Lesson completed" : "Mark lesson complete"
        );
        button.type = "button";
        button.disabled = complete;
        button.addEventListener("click", async () => {
          button.disabled = true;
          try {
            await apiRequest(`/training/lessons/${lesson.id}/progress/`, {
              method: "PUT",
              body: { status: "completed" }
            });
            lessonProgressRecords = lessonProgressRecords.filter(item => item.lesson !== lesson.id);
            lessonProgressRecords.push({
              lesson: lesson.id,
              course_title: content.title,
              status: "completed"
            });
            button.textContent = "Lesson completed";
            showPageAlert("Lesson progress was saved.", true);
          } catch (error) {
            showPortalError(error);
            button.disabled = false;
            return;
          }
          try {
            courseProgressRecords = await apiList("/training/progress/");
            renderProgress(courseProgressRecords);
          } catch (error) {
            showPortalError(error);
          }
        });
        lessonCard.append(button);
      }
      moduleCard.append(lessonCard);
    });
    container.append(moduleCard);
  });
}

async function loadCourseContent(slug) {
  const container = document.getElementById("courseContent");
  container.replaceChildren(createTextElement("p", "table-message", "Loading course materials…"));
  const enrolment = studentEnrolments.find(item => item.course_slug === slug);
  if (!enrolment || !["approved", "active", "completed"].includes(enrolment.status)) {
    container.replaceChildren(createTextElement("p", "empty-message", "Course materials require an approved enrolment."));
    return;
  }
  try {
    const content = await apiRequest(`/training/courses/${encodeURIComponent(slug)}/content/`);
    renderCourseContent(content, enrolment);
  } catch (error) {
    container.replaceChildren(createTextElement(
      "p",
      "empty-message",
      error.status >= 500
        ? "Course materials are temporarily unavailable."
        : error.message
    ));
  }
}

function openCourseMaterials(slug) {
  const navigationButton = document.querySelector('[data-view="materials"]');
  navigationButton?.click();
  const selector = document.getElementById("courseMaterialsSelect");
  selector.value = slug;
  loadCourseContent(slug);
}

function renderCourseSelector() {
  const selector = document.getElementById("courseMaterialsSelect");
  selector.replaceChildren(new Option("Select an enrolled course", ""));
  studentEnrolments
    .filter(enrolment => ["approved", "active", "completed"].includes(enrolment.status))
    .forEach(enrolment => selector.add(new Option(enrolment.course_title, enrolment.course_slug)));
}

function renderSiwesInfoRequests() {
  const container = document.getElementById("siwesInfoRequests");
  container.replaceChildren();
  const requests = siwesRecords.filter(record =>
    record.status === "awaiting_information" && record.information_requested
  );
  container.hidden = requests.length === 0;
  requests.forEach(record => {
    const card = createTextElement("article", "siwes-info-request", "");
    card.append(createTextElement("p", "", `${record.reference}: ${record.information_requested}`));
    const button = createTextElement("button", "subtle-button", "Update and resubmit");
    button.type = "button";
    button.addEventListener("click", () => {
      document.getElementById("siwesUpdatePanel").hidden = false;
      document.getElementById("siwesUpdateForm").dataset.reference = record.reference;
      setFormValues(document.getElementById("siwesUpdateForm"), record);
      showInlineMessage("siwesUpdateMessage", "");
      document.getElementById("siwesUpdatePanel").scrollIntoView({ behavior: "smooth", block: "start" });
    });
    card.append(button);
    container.append(card);
  });
}

async function loadCustomerPortal() {
  const [dashboard, profile, enquiryData, quotationData] = await Promise.all([
    apiRequest("/portal/customer/dashboard/"),
    apiRequest("/portal/customer/profile/"),
    apiList("/portal/customer/enquiries/"),
    apiList("/portal/customer/quotations/")
  ]);
  setAccountStatus(dashboard.accountStatus);
  document.getElementById("enquiryCount").textContent = dashboard.summary.enquiries;
  document.getElementById("awaitingCount").textContent = dashboard.summary.awaitingReview;
  document.getElementById("quotationCount").textContent = dashboard.summary.quotationStatusUpdated;
  showRecentRows(
    document.getElementById("recentRows"),
    document.getElementById("recentEmpty"),
    dashboard.recentActivity
  );

  enquiryRecords = enquiryData;
  quotationRecords = quotationData;
  showRows(
    document.getElementById("enquiryRows"),
    document.getElementById("enquiryEmpty"),
    enquiryRecords,
    "enquiry"
  );
  showRows(
    document.getElementById("quotationRows"),
    document.getElementById("quotationEmpty"),
    quotationRecords,
    "quotation"
  );
  fillProfileForm(profile);
}

function setupCustomerForms() {
  document.getElementById("enquiryForm").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const button = form.querySelector("button[type='submit']");
    button.disabled = true;
    showInlineMessage("enquiryMessage", "");
    const values = new FormData(form);
    const fullName = [currentUser.first_name, currentUser.last_name].filter(Boolean).join(" ");
    try {
      const result = await apiRequest("/portal/customer/enquiries/", {
        method: "POST",
        body: {
          full_name: fullName || currentUser.username,
          email: currentUser.email,
          phone: values.get("phone"),
          category: values.get("category"),
          service: values.get("service"),
          requirements: values.get("requirements")
        }
      });
      form.reset();
      showInlineMessage(
        "enquiryMessage",
        `Your enquiry was saved. Reference: ${result.reference}`,
        true
      );
      await loadCustomerPortal();
    } catch (error) {
      handleRequestError(error, "enquiryMessage");
    } finally {
      button.disabled = false;
    }
  });

  document.getElementById("profileForm").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const button = form.querySelector("button[type='submit']");
    button.disabled = true;
    showInlineMessage("profileMessage", "");
    const values = Object.fromEntries(new FormData(form).entries());
    try {
      const profile = await apiRequest("/portal/customer/profile/", {
        method: "PATCH",
        body: values
      });
      currentUser = profile.user;
      setWelcome(currentUser);
      showInlineMessage("profileMessage", "Your profile was updated.", true);
      fillProfileForm(profile);
    } catch (error) {
      handleRequestError(error, "profileMessage");
    } finally {
      button.disabled = false;
    }
  });
}

async function loadStudentPortal() {
  const [
    dashboard,
    profile,
    programmes,
    courses,
    enrolments,
    myCourses,
    schedules,
    attendance,
    progress,
    lessonProgress,
    certifications,
    applications
  ] = await Promise.all([
    apiRequest("/portal/student/dashboard/"),
    apiRequest("/portal/student/profile/"),
    apiList("/training/programmes/"),
    apiList("/training/courses/"),
    apiList("/training/enrolments/"),
    apiList("/training/my-courses/"),
    apiList("/training/schedules/"),
    apiList("/training/attendance/"),
    apiList("/training/progress/"),
    apiList("/training/lesson-progress/"),
    apiRequest("/portal/student/certification-preparation/"),
    apiList("/portal/siwes-applications/")
  ]);
  setAccountStatus(dashboard.accountStatus);
  document.getElementById("siwesCount").textContent = dashboard.siwes.totalApplications;
  document.getElementById("courseCount").textContent = myCourses.length;
  document.getElementById("examCount").textContent = certifications.practiceExams.length;
  studentEnrolments = enrolments;
  courseProgressRecords = progress;
  lessonProgressRecords = lessonProgress;
  siwesRecords = applications;
  renderProgrammes(programmes);
  renderAvailableCourses(courses);
  renderMyCourses();
  renderCourseSelector();
  renderSchedule(schedules);
  renderAttendance(attendance);
  renderProgress(courseProgressRecords);
  showRecentRows(
    document.getElementById("recentSiwesRows"),
    document.getElementById("recentSiwesEmpty"),
    dashboard.siwes.recentApplications
  );
  showRows(
    document.getElementById("siwesRows"),
    document.getElementById("siwesEmpty"),
    siwesRecords,
    "siwes"
  );
  renderSiwesInfoRequests();
  fillProfileForm(profile);
}

function setupStudentForms() {
  document.getElementById("siwesForm").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const button = form.querySelector("button[type='submit']");
    button.disabled = true;
    showInlineMessage("siwesMessage", "");
    const values = Object.fromEntries(new FormData(form).entries());
    values.duration_months = Number(values.duration_months);
    try {
      const result = await apiRequest("/portal/siwes-applications/", {
        method: "POST",
        body: values
      });
      form.reset();
      showInlineMessage(
        "siwesMessage",
        `Your application was submitted. Reference: ${result.application.reference}`,
        true
      );
      await loadStudentPortal();
    } catch (error) {
      handleRequestError(error, "siwesMessage");
    } finally {
      button.disabled = false;
    }
  });

  document.getElementById("siwesUpdateForm").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const button = form.querySelector("button[type='submit']");
    button.disabled = true;
    showInlineMessage("siwesUpdateMessage", "");
    const values = Object.fromEntries(new FormData(form).entries());
    values.duration_months = Number(values.duration_months);
    const reference = form.dataset.reference;
    try {
      await apiRequest(`/portal/siwes-applications/${encodeURIComponent(reference)}/`, {
        method: "PATCH",
        body: values
      });
      form.reset();
      delete form.dataset.reference;
      document.getElementById("siwesUpdatePanel").hidden = true;
      showPageAlert("Your updated SIWES application was resubmitted for review.", true);
      await loadStudentPortal();
    } catch (error) {
      handleRequestError(error, "siwesUpdateMessage");
    } finally {
      button.disabled = false;
    }
  });

  document.getElementById("cancelSiwesUpdate").addEventListener("click", () => {
    const form = document.getElementById("siwesUpdateForm");
    form.reset();
    delete form.dataset.reference;
    document.getElementById("siwesUpdatePanel").hidden = true;
    showInlineMessage("siwesUpdateMessage", "");
  });

  document.getElementById("courseMaterialsSelect").addEventListener("change", event => {
    if (event.currentTarget.value) loadCourseContent(event.currentTarget.value);
    else {
      document.getElementById("courseContent").replaceChildren(
        createTextElement("p", "empty-message", "Select an enrolled course to view its materials.")
      );
    }
  });

  document.getElementById("profileForm").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const button = form.querySelector("button[type='submit']");
    button.disabled = true;
    showInlineMessage("profileMessage", "");
    const values = Object.fromEntries(new FormData(form).entries());
    try {
      const profile = await apiRequest("/portal/student/profile/", {
        method: "PATCH",
        body: values
      });
      currentUser = profile.user;
      setWelcome(currentUser);
      showInlineMessage("profileMessage", "Your profile was updated.", true);
      fillProfileForm(profile);
    } catch (error) {
      handleRequestError(error, "profileMessage");
    } finally {
      button.disabled = false;
    }
  });
}

function setupPasswordForm() {
  document.getElementById("passwordForm").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const button = form.querySelector("button[type='submit']");
    button.disabled = true;
    showInlineMessage("passwordMessage", "");
    const body = Object.fromEntries(new FormData(form).entries());
    try {
      const result = await apiRequest("/auth/change-password/", {
        method: "POST",
        body
      });
      form.reset();
      showInlineMessage("passwordMessage", result.message, true);
    } catch (error) {
      handleRequestError(error, "passwordMessage");
    } finally {
      button.disabled = false;
    }
  });
}

async function setupLogout() {
  document.getElementById("logoutButton").addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await apiRequest("/auth/logout/", { method: "POST", body: {} });
      window.location.replace("login.html");
    } catch (error) {
      if (error.status === 401 || error.status === 403) {
        window.location.replace("login.html?expired=1");
        return;
      }
      showPageAlert("Could not sign out. Please try again.");
      button.disabled = false;
    }
  });
}

async function initializePortal() {
  setupNavigation();
  setupDetails();
  setupPasswordForm();
  setupLogout();
  if (expectedRole === "customer") setupCustomerForms();
  else setupStudentForms();

  try {
    const data = await apiRequest("/auth/me/");
    currentUser = data;
    if (data.role !== expectedRole) {
      const otherPortal = data.role === "customer"
        ? "customer-portal.html"
        : data.role === "student"
          ? "student-portal.html"
          : data.role === "instructor"
            ? "instructor-portal.html"
            : data.role === "staff"
              ? "staff-portal.html"
              : "";
      window.location.replace(otherPortal || "login.html?unavailable=1");
      return;
    }
    setWelcome(currentUser);
    if (expectedRole === "customer") await loadCustomerPortal();
    else await loadStudentPortal();
  } catch (error) {
    if (error.status === 401 || error.status === 403) {
      window.location.replace("login.html?expired=1");
      return;
    }
    showPageAlert("We could not load your portal. Check your connection and try again.");
  }
}

initializePortal();
