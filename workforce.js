const workforceRole = document.body.dataset.workforcePortal;
const apiOrigin = `${window.location.protocol}//${window.location.hostname}:8000`;
const apiRoot = `${apiOrigin}/api/v1`;
let csrfToken = "";
let currentUser = null;
let instructorDashboard = null;
let instructorCourses = [];
let instructorStudents = [];
let instructorSchedules = [];
let instructorEnrolments = [];
let instructorProgress = [];
let instructorLessonsByCourse = new Map();
let staffDashboard = null;
let staffCourses = [];
let staffSupervisors = [];
let staffApplications = [];
const loadedViews = new Set();

function element(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== "") node.textContent = text;
  return node;
}

function readErrorMessage(data, fallback) {
  if (typeof data.detail === "string") return data.detail;
  for (const [field, errors] of Object.entries(data)) {
    const value = Array.isArray(errors) ? errors.join(" ") : String(errors);
    if (value) return `${field}: ${value}`;
  }
  return fallback;
}

async function responseJson(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

async function getCsrfToken() {
  const response = await fetch(`${apiRoot}/auth/csrf/`, {
    credentials: "include",
    headers: { Accept: "application/json" }
  });
  const data = await responseJson(response);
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
  const isFormData = body instanceof FormData;
  if (body !== undefined && !isFormData) headers["Content-Type"] = "application/json";
  if (["POST", "PATCH", "PUT", "DELETE"].includes(method)) {
    if (!csrfToken) await getCsrfToken();
    headers["X-CSRFToken"] = csrfToken;
  }

  const response = await fetch(`${apiRoot}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : isFormData ? body : JSON.stringify(body)
  });
  const data = await responseJson(response);
  if (!response.ok) {
    const error = new Error(readErrorMessage(data, "The request could not be completed."));
    error.status = response.status;
    error.expiredSession = response.status === 401
      || (
        response.status === 403
        && data.detail === "Authentication credentials were not provided."
      );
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
  const rows = [...page.results];
  const base = new URL(apiRoot);
  const visited = new Set();
  while (page.next) {
    const next = new URL(page.next, `${apiRoot}${path}`);
    if (next.origin !== base.origin || !next.pathname.startsWith(`${base.pathname}/`)) {
      throw new Error("The service returned an invalid pagination link.");
    }
    if (visited.has(next.href)) throw new Error("The service returned a repeated pagination link.");
    visited.add(next.href);
    const nextPath = `${next.pathname.slice(base.pathname.length)}${next.search}`;
    page = await apiRequest(nextPath);
    if (!Array.isArray(page.results)) {
      throw new Error("The service returned an invalid list response.");
    }
    rows.push(...page.results);
  }
  return rows;
}

function showAlert(message, success = false) {
  const alert = document.getElementById("pageAlert");
  alert.textContent = message;
  alert.classList.toggle("success", success);
  alert.hidden = !message;
}

function showInline(id, message, success = false) {
  const target = document.getElementById(id);
  if (!target) return;
  target.textContent = message;
  target.classList.toggle("success", success);
}

function presentError(error, messageId) {
  if (error.expiredSession) {
    window.location.replace("login.html?expired=1");
    return;
  }
  const message = error.status >= 500
    ? "The service is temporarily unavailable. Please try again."
    : error.message;
  if (messageId) showInline(messageId, message);
  else showAlert(message);
}

function fullName(user) {
  return [user.first_name, user.last_name].filter(Boolean).join(" ") || user.username || "there";
}

function displayDate(value) {
  if (!value) return "—";
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value)
    ? new Date(`${value}T00:00:00`)
    : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric"
  }).format(date);
}

function displayTime(value) {
  if (!value) return "—";
  const [hours, minutes] = value.split(":");
  const date = new Date();
  date.setHours(Number(hours), Number(minutes), 0, 0);
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(date);
}

function statusLabel(status) {
  const labels = {
    under_review: "Under review",
    awaiting_information: "Awaiting information",
    placement_assigned: "Placement assigned",
    in_progress: "In progress",
    completed: "Completed",
    approved: "Approved",
    rejected: "Rejected",
    declined: "Declined",
    pending: "Pending",
    submitted: "Submitted",
    withdrawn: "Withdrawn",
    scheduled: "Scheduled",
    cancelled: "Cancelled",
    present: "Present",
    absent: "Absent",
    late: "Late",
    excused: "Excused"
  };
  return labels[status] || String(status || "Unknown").replaceAll("_", " ");
}

function addStatusCell(row, status) {
  const cell = element("td");
  const badge = element("span", `status-badge status-${status || "neutral"}`, statusLabel(status));
  cell.append(badge);
  row.append(cell);
  return cell;
}

function addCell(row, value) {
  row.append(element("td", "", value == null || value === "" ? "—" : String(value)));
}

function setTableMessage(id, message, emptyId) {
  const tbody = document.getElementById(id);
  tbody.replaceChildren();
  const row = element("tr");
  row.append(element("td", "table-message", message));
  row.firstChild.colSpan = tbody.closest("table").querySelectorAll("thead th").length || 1;
  tbody.append(row);
  if (emptyId) document.getElementById(emptyId).hidden = true;
}

function showEmpty(id, emptyId, message) {
  const tbody = document.getElementById(id);
  tbody.replaceChildren();
  document.getElementById(emptyId).hidden = false;
  if (message) document.getElementById(emptyId).textContent = message;
}

function setSelectOptions(select, options, placeholder, selectedValue = "") {
  select.replaceChildren();
  if (placeholder) {
    const option = element("option", "", placeholder);
    option.value = "";
    select.append(option);
  }
  for (const row of options) {
    const option = element("option", "", row.label);
    option.value = String(row.value);
    select.append(option);
  }
  if (selectedValue && [...select.options].some(option => option.value === String(selectedValue))) {
    select.value = String(selectedValue);
  }
}

function displayName(row) {
  return row.name || row.student_name || row.full_name || row.username || "—";
}

function setupNavigation() {
  const sidebar = document.getElementById("portalSidebar");
  const toggle = document.getElementById("mobileNavToggle");
  const backdrop = document.getElementById("sidebarBackdrop");
  const closeMenu = () => {
    sidebar.classList.remove("is-open");
    backdrop.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
  };
  toggle.addEventListener("click", () => {
    const open = sidebar.classList.toggle("is-open");
    backdrop.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
  });
  backdrop.addEventListener("click", closeMenu);
  document.querySelectorAll(".portal-nav-link").forEach(button => {
    button.addEventListener("click", async () => {
      const viewName = button.dataset.view;
      document.querySelectorAll(".portal-nav-link").forEach(link => {
        link.classList.toggle("is-active", link === button);
      });
      document.querySelectorAll(".portal-view").forEach(view => {
        const active = view.id === `view-${viewName}`;
        view.hidden = !active;
        view.classList.toggle("is-visible", active);
      });
      closeMenu();
      await loadView(viewName);
    });
  });
  document.querySelectorAll("[data-open-view]").forEach(button => {
    button.addEventListener("click", () => {
      document.querySelector(`[data-view="${button.dataset.openView}"]`)?.click();
    });
  });
}

function setAccountHeader(user) {
  const name = fullName(user);
  document.getElementById("welcomeName").textContent = name;
  document.getElementById("sidebarName").textContent = name;
  document.getElementById("topbarUser").textContent = user.email || name;
  document.getElementById("sidebarInitials").textContent = name
    .split(/\s+/)
    .slice(0, 2)
    .map(part => part[0])
    .join("")
    .toUpperCase();
}

function setupLogout() {
  document.getElementById("logoutButton").addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await apiRequest("/auth/logout/", { method: "POST", body: {} });
      window.location.replace("login.html");
    } catch (error) {
      presentError(error);
      button.disabled = false;
    }
  });
}

function setupAccountForms() {
  const profileForm = document.getElementById("profileForm");
  if (!profileForm.dataset.bound) {
    profileForm.dataset.bound = "true";
    for (const field of ["first_name", "last_name", "email"]) {
      profileForm.elements[field].value = currentUser[field] || "";
    }
    profileForm.addEventListener("submit", async event => {
      event.preventDefault();
      if (!profileForm.reportValidity()) return;
      const button = profileForm.querySelector("button");
      button.disabled = true;
      try {
        const values = new FormData(profileForm);
        currentUser = await apiRequest("/auth/me/", {
          method: "PATCH",
          body: {
            first_name: values.get("first_name"),
            last_name: values.get("last_name"),
            email: values.get("email")
          }
        });
        setAccountHeader(currentUser);
        showInline("profileMessage", "Profile updated.", true);
        showAlert("Account profile updated.", true);
      } catch (error) {
        presentError(error, "profileMessage");
      } finally {
        button.disabled = false;
      }
    });
  }

  const passwordForm = document.getElementById("passwordForm");
  if (!passwordForm.dataset.bound) {
    passwordForm.dataset.bound = "true";
    passwordForm.addEventListener("submit", async event => {
      event.preventDefault();
      if (!passwordForm.reportValidity()) return;
      const values = new FormData(passwordForm);
      if (values.get("new_password") !== values.get("confirm_new_password")) {
        showInline("passwordMessage", "The new passwords do not match.");
        return;
      }
      const button = passwordForm.querySelector("button");
      button.disabled = true;
      try {
        await apiRequest("/auth/change-password/", {
          method: "POST",
          body: Object.fromEntries(values.entries())
        });
        passwordForm.reset();
        showInline("passwordMessage", "Password changed.", true);
        showAlert("Your password was changed.", true);
      } catch (error) {
        presentError(error, "passwordMessage");
      } finally {
        button.disabled = false;
      }
    });
  }
}

function navigateToRole(role) {
  const destinations = {
    customer: "customer-portal.html",
    student: "student-portal.html",
    instructor: "instructor-portal.html",
    staff: "staff-portal.html"
  };
  if (role === "administrator") return `${apiOrigin}/admin/`;
  return destinations[role] || "login.html?unavailable=1";
}

function setLoaded(viewName) {
  loadedViews.add(viewName);
}

async function loadView(viewName) {
  if (loadedViews.has(viewName)) return;
  try {
    if (workforceRole === "instructor") {
      const loaders = {
        courses: loadInstructorCourses,
        students: loadInstructorStudents,
        schedule: loadInstructorSchedule,
        materials: loadInstructorMaterials,
        attendance: loadInstructorAttendanceView,
        progress: loadInstructorProgress,
        settings: setupAccountForms
      };
      if (loaders[viewName]) await loaders[viewName]();
    } else {
      const loaders = {
        students: loadStaffStudents,
        courses: loadStaffCourses,
        enrolments: loadStaffEnrolments,
        "siwes-applications": loadStaffApplications,
        placements: loadStaffPlacements,
        schedules: loadStaffSchedules,
        reports: loadStaffReports,
        settings: setupAccountForms
      };
      if (loaders[viewName]) await loaders[viewName]();
    }
    setLoaded(viewName);
  } catch (error) {
    presentError(error);
  }
}

function createActionButton(label, action, className = "subtle-button") {
  const button = element("button", className, label);
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

function renderInstructorDashboard(data) {
  instructorDashboard = data;
  instructorCourses = data.courses || [];
  document.getElementById("assignedCoursesCount").textContent = data.summary.assigned_courses;
  document.getElementById("instructorStudentsCount").textContent = data.summary.enrolled_students;
  document.getElementById("upcomingClassesCount").textContent = data.summary.upcoming_classes;

  const progressBody = document.getElementById("instructorCourseProgressRows");
  progressBody.replaceChildren();
  if (!data.course_progress.length) {
    showEmpty("instructorCourseProgressRows", "instructorCourseProgressEmpty");
  } else {
    document.getElementById("instructorCourseProgressEmpty").hidden = true;
    for (const course of data.course_progress) {
      const row = element("tr");
      addCell(row, course.course_title);
      addCell(row, course.enrolled_students);
      addCell(row, course.completed_students);
      addCell(row, course.completed_lessons);
      addCell(row, course.attendance_records);
      progressBody.append(row);
    }
  }

  const upcomingBody = document.getElementById("instructorUpcomingRows");
  upcomingBody.replaceChildren();
  if (!data.upcoming_classes.length) {
    showEmpty("instructorUpcomingRows", "instructorUpcomingEmpty");
  } else {
    document.getElementById("instructorUpcomingEmpty").hidden = true;
    for (const session of data.upcoming_classes) {
      const row = element("tr");
      addCell(row, displayDate(session.date));
      addCell(row, `${displayTime(session.start_time)}–${displayTime(session.end_time)}`);
      addCell(row, session.course_title);
      addCell(row, session.location || session.meeting_url);
      upcomingBody.append(row);
    }
  }

  const attentionList = document.getElementById("attendanceAttentionList");
  attentionList.replaceChildren();
  if (!data.attendance_attention.length) {
    document.getElementById("attendanceAttentionEmpty").hidden = false;
  } else {
    document.getElementById("attendanceAttentionEmpty").hidden = true;
    for (const item of data.attendance_attention) {
      const line = element("div", "workforce-list-item");
      line.append(element("strong", "", item.course_title));
      line.append(element("span", "", `${displayDate(item.date)} · ${item.missing_students} attendance record(s) missing`));
      attentionList.append(line);
    }
  }
}

function renderInstructorCourses() {
  const cards = document.getElementById("instructorCourseCards");
  cards.replaceChildren();
  if (!instructorCourses.length) {
    document.getElementById("instructorCoursesEmpty").hidden = false;
    return;
  }
  document.getElementById("instructorCoursesEmpty").hidden = true;
  for (const course of instructorCourses) {
    const card = element("article", "training-card");
    card.append(element("h3", "", course.title));
    card.append(element("p", "", course.description || "No course description is available."));
    const meta = element("div", "training-card-meta");
    meta.append(element("span", "", course.programme_title || "Training programme"));
    meta.append(element("span", "", `${course.duration_hours} hours`));
    meta.append(element("span", "", course.level));
    card.append(meta);
    const actions = element("div", "training-card-actions");
    actions.append(element("span", "", course.can_manage_materials ? "Materials management enabled" : "Assigned course"));
    actions.append(createActionButton("Open materials", () => {
      const alreadyLoaded = loadedViews.has("materials");
      document.getElementById("instructorMaterialsCourse").value = String(course.id);
      document.querySelector('[data-view="materials"]').click();
      if (alreadyLoaded) loadCourseMaterials(course.id).catch(presentError);
    }));
    card.append(actions);
    cards.append(card);
  }
}

async function loadInstructorDashboard() {
  const data = await apiRequest("/training/instructor/dashboard/");
  renderInstructorDashboard(data);
  setLoaded("overview");
}

async function loadInstructorCourses() {
  renderInstructorCourses();
}

function renderInstructorStudents() {
  const body = document.getElementById("instructorStudentRows");
  body.replaceChildren();
  const filter = document.getElementById("instructorStudentCourse").value;
  const rows = instructorStudents.filter(student => !filter || String(student.course) === filter);
  if (!rows.length) {
    showEmpty("instructorStudentRows", "instructorStudentsEmpty");
    return;
  }
  document.getElementById("instructorStudentsEmpty").hidden = true;
  for (const student of rows) {
    const row = element("tr");
    addCell(row, student.student_name);
    addCell(row, student.student_email);
    addCell(row, student.course_title);
    addStatusCell(row, student.status);
    addCell(row, `${student.progress?.lessons_completed ?? 0}/${student.progress?.lessons_total ?? 0}`);
    addCell(row, student.progress?.attendance_percentage == null
      ? "—"
      : `${student.progress.attendance_percentage}%`);
    body.append(row);
  }
}

async function loadInstructorStudents() {
  instructorStudents = await apiList("/training/instructor/students/");
  const courseSelect = document.getElementById("instructorStudentCourse");
  setSelectOptions(
    courseSelect,
    instructorCourses.map(course => ({ value: course.id, label: course.title })),
    "All assigned courses"
  );
  renderInstructorStudents();
  courseSelect.addEventListener("change", renderInstructorStudents);
}

function renderSchedules() {
  const body = document.getElementById("instructorScheduleRows");
  body.replaceChildren();
  if (!instructorSchedules.length) {
    showEmpty("instructorScheduleRows", "instructorScheduleEmpty");
    return;
  }
  document.getElementById("instructorScheduleEmpty").hidden = true;
  for (const session of instructorSchedules) {
    const row = element("tr");
    addCell(row, displayDate(session.date));
    addCell(row, `${displayTime(session.start_time)}–${displayTime(session.end_time)}`);
    addCell(row, session.course_title);
    addCell(row, session.location || session.meeting_url);
    addStatusCell(row, session.status);
    body.append(row);
  }
}

async function loadInstructorSchedule() {
  instructorSchedules = await apiList("/training/instructor/schedules/");
  renderSchedules();
  const select = document.getElementById("attendanceScheduleSelect");
  setSelectOptions(
    select,
    instructorSchedules.map(item => ({
      value: item.id,
      label: `${displayDate(item.date)} · ${item.course_title} · ${displayTime(item.start_time)}`
    })),
    "Select a session"
  );
  select.addEventListener("change", loadSelectedAttendance);
}

function appendLessonForm(module, lesson, canEdit) {
  const form = element("form", "lesson-editor-form");
  const title = element("input");
  title.name = "title";
  title.maxLength = 180;
  title.required = true;
  title.value = lesson?.title || "";
  const position = element("input");
  position.name = "position";
  position.type = "number";
  position.min = "1";
  position.required = true;
  position.value = lesson?.position || String((module.lessons?.length || 0) + 1);
  const content = element("textarea");
  content.name = "text_content";
  content.rows = 3;
  content.maxLength = 10000;
  content.value = lesson?.text_content || "";
  const resource = element("input");
  resource.name = "resource_url";
  resource.type = "url";
  resource.placeholder = "Optional HTTPS resource URL";
  resource.value = lesson?.resource_url || "";
  const video = element("input");
  video.name = "video_url";
  video.type = "url";
  video.placeholder = "Optional HTTPS video URL";
  video.value = lesson?.video_url || "";
  const exercise = element("textarea");
  exercise.name = "practical_exercise";
  exercise.rows = 2;
  exercise.placeholder = "Optional practical exercise";
  exercise.value = lesson?.practical_exercise || "";
  const file = element("input");
  file.name = "pdf_document";
  file.type = "file";
  file.accept = "application/pdf,.pdf";
  const fields = [
    ["Lesson title", title],
    ["Position", position],
    ["Lesson content", content],
    ["HTTPS resource URL", resource],
    ["HTTPS video URL", video],
    ["Practical exercise", exercise],
    ["PDF document (optional)", file]
  ];
  for (const [label, input] of fields) {
    const wrapper = element("label");
    wrapper.append(element("span", "", label), input);
    form.append(wrapper);
  }
  const message = element("p", "inline-message");
  message.setAttribute("role", "status");
  form.append(message);
  const submit = element("button", "primary-button", lesson ? "Save lesson" : "Add lesson");
  submit.type = "submit";
  submit.disabled = !canEdit;
  form.append(submit);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!canEdit || !form.reportValidity()) return;
    submit.disabled = true;
    try {
      const data = new FormData(form);
      if (!data.get("pdf_document")?.size) data.delete("pdf_document");
      const url = lesson
        ? `/training/instructor/lessons/${lesson.id}/`
        : `/training/instructor/modules/${module.id}/lessons/`;
      await apiRequest(url, { method: lesson ? "PATCH" : "POST", body: data });
      message.textContent = "";
      showAlert("Lesson saved.", true);
      await loadCourseMaterials(document.getElementById("instructorMaterialsCourse").value);
    } catch (error) {
      message.textContent = error.status >= 500
        ? "The service is temporarily unavailable."
        : error.message;
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

function renderCourseContent(content) {
  const container = document.getElementById("instructorModules");
  container.replaceChildren();
  instructorLessonsByCourse.set(String(content.id), content.modules.flatMap(module =>
    module.lessons.map(lesson => ({ ...lesson, module_id: module.id, module_title: module.title }))
  ));
  const selectedCourse = instructorCourses.find(course => String(course.id) === String(content.id));
  const canEdit = Boolean(selectedCourse?.can_manage_materials);
  if (!content.modules.length) {
    container.append(element("p", "empty-message", "No modules have been added to this course yet."));
  }
  for (const module of content.modules) {
    const card = element("article", "module-card");
    card.append(element("h2", "", `${module.position}. ${module.title}`));
    if (module.description) card.append(element("p", "", module.description));
    for (const lesson of module.lessons) {
      const lessonCard = element("article", "lesson-card");
      lessonCard.append(element("h3", "", `${lesson.position}. ${lesson.title}`));
      if (lesson.text_content) lessonCard.append(element("p", "", lesson.text_content));
      if (lesson.practical_exercise) lessonCard.append(element("p", "", `Exercise: ${lesson.practical_exercise}`));
      const links = element("div", "lesson-links");
      for (const [label, url] of [
        ["Course resource", lesson.resource_url],
        ["Video", lesson.video_url],
        ["PDF document", lesson.document_url]
      ]) {
        if (!url) continue;
        const link = element("a", "", label);
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        links.append(link);
      }
      if (links.childElementCount) lessonCard.append(links);
      lessonCard.append(appendLessonForm(module, lesson, canEdit));
      card.append(lessonCard);
    }
    const newLessonHeading = element("h3", "workforce-form-heading", "Add a lesson");
    card.append(newLessonHeading, appendLessonForm(module, null, canEdit));
    container.append(card);
  }
}

async function loadCourseMaterials(courseId) {
  if (!courseId) return;
  const course = instructorCourses.find(item => String(item.id) === String(courseId));
  const form = document.getElementById("moduleForm");
  form.hidden = !course?.can_manage_materials;
  if (form.dataset.bound !== "true") {
    form.dataset.bound = "true";
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const selected = document.getElementById("instructorMaterialsCourse").value;
      if (!selected || !form.reportValidity()) return;
      const button = form.querySelector("button");
      button.disabled = true;
      try {
        const values = Object.fromEntries(new FormData(form).entries());
        values.position = Number(values.position);
        await apiRequest(`/training/instructor/courses/${selected}/modules/`, {
          method: "POST",
          body: values
        });
        form.reset();
        showAlert("Module added.", true);
        await loadCourseMaterials(selected);
      } catch (error) {
        presentError(error);
      } finally {
        button.disabled = false;
      }
    });
  }
  try {
    const content = await apiRequest(`/training/courses/${encodeURIComponent(course.slug)}/content/`);
    renderCourseContent(content);
  } catch (error) {
    presentError(error);
  }
}

async function loadInstructorMaterials() {
  const select = document.getElementById("instructorMaterialsCourse");
  const selectedCourse = select.value;
  setSelectOptions(
    select,
    instructorCourses.map(course => ({ value: course.id, label: course.title })),
    "Select a course",
    selectedCourse
  );
  select.addEventListener("change", () => loadCourseMaterials(select.value));
  if (instructorCourses.length) await loadCourseMaterials(instructorCourses[0].id);
  else {
    document.getElementById("instructorModules").replaceChildren(
      element("p", "empty-message", "No assigned courses are available.")
    );
  }
}

async function loadSelectedAttendance() {
  const scheduleId = document.getElementById("attendanceScheduleSelect").value;
  const body = document.getElementById("instructorAttendanceRows");
  body.replaceChildren();
  document.getElementById("saveAttendanceButton").disabled = true;
  if (!scheduleId) {
    setTableMessage("instructorAttendanceRows", "Select a session to load attendance.");
    return;
  }
  const schedule = instructorSchedules.find(item => String(item.id) === scheduleId);
  try {
    const [records, enrolments] = await Promise.all([
      apiRequest(`/training/instructor/attendance/${scheduleId}/`),
      instructorEnrolments.length
        ? Promise.resolve(instructorEnrolments)
        : apiList("/training/instructor/enrolments/")
    ]);
    instructorEnrolments = enrolments;
    const enrolled = enrolments.filter(item =>
      String(item.course) === String(schedule.course)
      && ["approved", "active", "completed"].includes(item.status)
    );
    const byEnrolment = new Map(records.map(record => [String(record.enrolment), record]));
    if (!enrolled.length) {
      showEmpty("instructorAttendanceRows", "instructorAttendanceEmpty");
      return;
    }
    document.getElementById("instructorAttendanceEmpty").hidden = true;
    for (const item of enrolled) {
      const row = element("tr");
      addCell(row, item.student_name);
      addCell(row, byEnrolment.has(String(item.id))
        ? statusLabel(byEnrolment.get(String(item.id)).status)
        : "Not recorded");
      const select = element("select", "attendance-choice");
      select.dataset.enrolment = item.id;
      setSelectOptions(select, [
        { value: "present", label: "Present" },
        { value: "absent", label: "Absent" },
        { value: "late", label: "Late" },
        { value: "excused", label: "Excused" }
      ], "Choose status", byEnrolment.get(String(item.id))?.status || "");
      const cell = element("td");
      cell.append(select);
      row.append(cell);
      body.append(row);
    }
    const canManage = Boolean(instructorCourses.find(course =>
      String(course.id) === String(schedule.course)
    )?.can_manage_attendance);
    const saveButton = document.getElementById("saveAttendanceButton");
    saveButton.disabled = !canManage;
    saveButton.textContent = canManage ? "Save attendance" : "Attendance updates are not enabled for this assignment";
    saveButton.onclick = saveAttendance;
  } catch (error) {
    presentError(error);
  }
}

async function saveAttendance() {
  const scheduleId = document.getElementById("attendanceScheduleSelect").value;
  const selections = [...document.querySelectorAll(".attendance-choice")];
  const entries = selections
    .filter(select => select.value)
    .map(select => ({
      enrolment: Number(select.dataset.enrolment),
      status: select.value
    }));
  if (!entries.length) {
    showAlert("Choose an attendance status for at least one student.");
    return;
  }
  const button = document.getElementById("saveAttendanceButton");
  button.disabled = true;
  try {
    await apiRequest(`/training/instructor/attendance/${scheduleId}/`, {
      method: "POST",
      body: entries
    });
    showAlert("Attendance records saved.", true);
    await loadSelectedAttendance();
  } catch (error) {
    presentError(error);
  } finally {
    button.disabled = false;
  }
}

function populateProgressForm() {
  const allowedCourses = instructorCourses.filter(course => course.can_manage_progress);
  const formPanel = document.getElementById("progressFormPanel");
  formPanel.hidden = !allowedCourses.length;
  const courseSelect = document.getElementById("progressCourse");
  setSelectOptions(
    courseSelect,
    allowedCourses.map(course => ({ value: course.id, label: course.title })),
    "Choose a course"
  );
  const fillCourseInputs = async () => {
    const courseId = courseSelect.value;
    const course = allowedCourses.find(item => String(item.id) === courseId);
    const enrollments = await apiList("/training/instructor/enrolments/");
    instructorEnrolments = enrollments;
    const matching = enrollments.filter(item =>
      String(item.course) === courseId
      && ["approved", "active", "completed"].includes(item.status)
    );
    setSelectOptions(
      document.getElementById("progressEnrolment"),
      matching.map(item => ({ value: item.id, label: item.student_name })),
      "Choose a student"
    );
    const cached = instructorLessonsByCourse.get(courseId);
    let lessons = cached;
    if (!lessons && course) {
      const content = await apiRequest(`/training/courses/${encodeURIComponent(course.slug)}/content/`);
      lessons = content.modules.flatMap(module =>
        module.lessons.map(lesson => ({ ...lesson, module_title: module.title }))
      );
      instructorLessonsByCourse.set(courseId, lessons);
    }
    setSelectOptions(
      document.getElementById("progressLesson"),
      (lessons || []).map(lesson => ({
        value: lesson.id,
        label: `${lesson.module_title} · ${lesson.title}`
      })),
      "Choose a lesson"
    );
  };
  if (!courseSelect.dataset.bound) {
    courseSelect.dataset.bound = "true";
    courseSelect.addEventListener("change", () => fillCourseInputs().catch(presentError));
  }
  if (!document.getElementById("instructorProgressForm").dataset.bound) {
    const form = document.getElementById("instructorProgressForm");
    form.dataset.bound = "true";
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      const button = form.querySelector("button");
      button.disabled = true;
      try {
        const data = new FormData(form);
        await apiRequest("/training/instructor/progress/", {
          method: "POST",
          body: {
            enrolment: Number(data.get("enrolment")),
            lesson: Number(data.get("lesson")),
            status: data.get("status")
          }
        });
        showInline("progressMessage", "Progress saved.", true);
        showAlert("Lesson progress updated.", true);
        instructorProgress = await apiList("/training/instructor/progress/");
        renderInstructorProgress();
      } catch (error) {
        presentError(error, "progressMessage");
      } finally {
        button.disabled = false;
      }
    });
  }
  if (allowedCourses.length) fillCourseInputs().catch(presentError);
}

function renderInstructorProgress() {
  const body = document.getElementById("instructorProgressRows");
  body.replaceChildren();
  if (!instructorProgress.length) {
    showEmpty("instructorProgressRows", "instructorProgressEmpty");
    return;
  }
  document.getElementById("instructorProgressEmpty").hidden = true;
  for (const progress of instructorProgress) {
    const row = element("tr");
    const enrolment = instructorEnrolments.find(item => item.id === progress.enrolment);
    addCell(row, enrolment?.student_name || "Student");
    addCell(row, progress.course_title);
    addCell(row, progress.lesson_title);
    addStatusCell(row, progress.status);
    addCell(row, displayDate(progress.updated_at));
    body.append(row);
  }
}

async function loadInstructorProgress() {
  [instructorProgress, instructorEnrolments] = await Promise.all([
    apiList("/training/instructor/progress/"),
    apiList("/training/instructor/enrolments/")
  ]);
  populateProgressForm();
  renderInstructorProgress();
}

async function loadInstructorAttendanceView() {
  if (!instructorSchedules.length) await loadInstructorSchedule();
  if (!instructorEnrolments.length) {
    instructorEnrolments = await apiList("/training/instructor/enrolments/");
  }
}

function getStaffPermissions() {
  return staffDashboard?.permissions || {};
}

function can(capability) {
  const permissions = getStaffPermissions();
  if (capability === "placement_workspace") {
    return permissions.view_placements
      || (permissions.add_placements && permissions.view_siwes);
  }
  if (capability === "schedule_workspace") {
    return permissions.view_schedules || permissions.add_schedules;
  }
  if (capability === "view_reports") {
    return [
      permissions.view_enrolments,
      permissions.view_siwes,
      permissions.view_attendance,
      permissions.view_schedules
    ].some(Boolean);
  }
  return Boolean(permissions[capability]);
}

function setStaffAccess() {
  document.querySelectorAll("[data-capability]").forEach(button => {
    button.hidden = !can(button.dataset.capability);
  });
  const permissions = getStaffPermissions();
  const labels = {
    view_students: "View student accounts",
    view_courses: "View training courses",
    view_enrolments: "View enrolments",
    manage_enrolments: "Review enrolments",
    view_siwes: "View SIWES applications",
    review_siwes: "Review SIWES applications",
    view_placements: "View SIWES placements",
    add_placements: "Assign SIWES placements",
    change_placements: "Update SIWES placements",
    view_schedules: "View training schedules",
    add_schedules: "Create training schedules",
    change_schedules: "Update training schedules",
    view_attendance: "View attendance reports"
  };
  const list = document.getElementById("staffCapabilityList");
  list.replaceChildren();
  for (const [key, label] of Object.entries(labels)) {
    const item = element("div", "capability-item");
    item.append(element("span", "", label));
    item.append(element("span", permissions[key] ? "capability-enabled" : "capability-disabled", permissions[key] ? "Granted" : "Not granted"));
    list.append(item);
  }
  document.getElementById("staffPermissionsCount").textContent =
    Object.values(permissions).filter(Boolean).length;
}

function renderStaffSummary(summary) {
  const labels = {
    student_accounts: ["Student accounts", "Student accounts in the system", "icon-blue"],
    customer_accounts: ["Customer accounts", "Customer accounts in the system", "icon-amber"],
    pending_enrolments: ["Pending enrolments", "Requests awaiting a decision", "icon-green"],
    siwes_applications_requiring_review: ["SIWES reviews", "Submitted or under-review applications", "icon-blue"],
    upcoming_training_sessions: ["Upcoming sessions", "Scheduled training sessions", "icon-amber"]
  };
  const cards = document.getElementById("staffSummaryCards");
  cards.replaceChildren();
  const entries = Object.entries(summary);
  if (!entries.length) {
    const card = element("article", "summary-card");
    card.append(element("span", "summary-icon icon-blue", "◫"));
    const detail = element("div");
    detail.append(element("p", "", "Permission-scoped overview"), element("strong", "", "Limited access"));
    card.append(detail, element("small", "", "Your account has no overview permissions yet."));
    cards.append(card);
    return;
  }
  for (const [key, value] of entries) {
    const [title, subtitle, iconClass] = labels[key] || [key.replaceAll("_", " "), "Operational records", "icon-blue"];
    const card = element("article", "summary-card");
    card.append(element("span", `summary-icon ${iconClass}`, "◫"));
    const detail = element("div");
    detail.append(element("p", "", title), element("strong", "", value));
    card.append(detail, element("small", "", subtitle));
    cards.append(card);
  }
}

function renderStaffActivity(rows) {
  const body = document.getElementById("staffActivityRows");
  body.replaceChildren();
  if (!rows.length) {
    showEmpty("staffActivityRows", "staffActivityEmpty");
    return;
  }
  document.getElementById("staffActivityEmpty").hidden = true;
  for (const activity of rows) {
    const row = element("tr");
    addCell(row, activity.kind);
    addCell(row, activity.detail);
    addCell(row, displayDate(activity.date));
    body.append(row);
  }
}

async function loadStaffDashboard() {
  staffDashboard = await apiRequest("/staff/dashboard/");
  setAccountHeader(staffDashboard.user);
  renderStaffSummary(staffDashboard.summary || {});
  renderStaffActivity(staffDashboard.recent_activity || []);
  setStaffAccess();
  setLoaded("overview");
}

async function loadStaffCourses() {
  staffCourses = await apiList("/staff/courses/");
  const body = document.getElementById("staffCourseRows");
  body.replaceChildren();
  if (!staffCourses.length) {
    showEmpty("staffCourseRows", "staffCoursesEmpty");
    return;
  }
  document.getElementById("staffCoursesEmpty").hidden = true;
  for (const course of staffCourses) {
    const row = element("tr");
    addCell(row, course.title);
    addCell(row, course.programme_title);
    addCell(row, course.level);
    addCell(row, `${course.duration_hours} hours`);
    addCell(row, (course.instructors || []).map(item => item.name).join(", "));
    body.append(row);
  }
  for (const id of ["staffStudentCourse", "scheduleCourse"]) {
    const select = document.getElementById(id);
    if (select) {
      setSelectOptions(
        select,
        staffCourses.map(course => ({
          value: id === "staffStudentCourse" ? course.slug : course.id,
          label: `${course.title} · ${course.programme_title}`
        })),
        id === "staffStudentCourse" ? "All courses" : "Choose a course"
      );
    }
  }
}

async function loadStaffSupervisors() {
  if (!can("view_students")) return [];
  staffSupervisors = await apiList("/staff/supervisors/");
  for (const id of ["placementSupervisor", "scheduleInstructor"]) {
    const select = document.getElementById(id);
    if (!select) continue;
    const placeholder = id === "placementSupervisor" ? "No supervisor assigned" : "Unassigned";
    setSelectOptions(
      select,
      staffSupervisors
        .filter(user => id !== "scheduleInstructor" || user.role === "instructor")
        .map(user => ({ value: user.id, label: `${displayName(user)} · ${user.role}` })),
      placeholder
    );
  }
  return staffSupervisors;
}

function renderStaffStudents(rows) {
  const body = document.getElementById("staffStudentRows");
  body.replaceChildren();
  if (!rows.length) {
    showEmpty("staffStudentRows", "staffStudentsEmpty");
    return;
  }
  document.getElementById("staffStudentsEmpty").hidden = true;
  for (const student of rows) {
    const profile = student.profile || {};
    const row = element("tr");
    addCell(row, displayName(student));
    addCell(row, student.email);
    addStatusCell(row, student.is_active ? "active" : "withdrawn");
    addCell(row, profile.institution);
    addCell(row, profile.department);
    body.append(row);
  }
}

async function loadStaffStudents(query = "") {
  if (can("view_courses") && !staffCourses.length) await loadStaffCourses();
  const rows = await apiList(`/staff/students/${query}`);
  renderStaffStudents(rows);
  const form = document.getElementById("studentFilterForm");
  if (!form.dataset.bound) {
    form.dataset.bound = "true";
    form.addEventListener("submit", event => {
      event.preventDefault();
      const values = new FormData(form);
      const params = new URLSearchParams();
      for (const key of ["search", "course", "enrolment_status"]) {
        const value = String(values.get(key) || "").trim();
        if (value) params.set(key, value);
      }
      loadStaffStudents(params.size ? `?${params}` : "").catch(presentError);
    });
  }
  form.querySelector('[name="course"]').disabled = !can("view_enrolments") || !can("view_courses");
  form.querySelector('[name="enrolment_status"]').disabled = !can("view_enrolments");
}

async function loadStaffEnrolments() {
  const status = document.getElementById("enrolmentStatusFilter").value;
  const rows = await apiList(`/staff/enrolments/${status ? `?status=${encodeURIComponent(status)}` : ""}`);
  const body = document.getElementById("staffEnrolmentRows");
  body.replaceChildren();
  if (!rows.length) {
    showEmpty("staffEnrolmentRows", "staffEnrolmentsEmpty");
    return;
  }
  document.getElementById("staffEnrolmentsEmpty").hidden = true;
  for (const enrolment of rows) {
    const row = element("tr");
    addCell(row, enrolment.student_name);
    addCell(row, enrolment.course_title);
    addCell(row, enrolment.programme_title);
    addCell(row, displayDate(enrolment.requested_at));
    addStatusCell(row, enrolment.status);
    const actions = element("td");
    if (can("manage_enrolments")) {
      const form = element("form", "workforce-action-form");
      const statusSelect = element("select");
      const allowed = {
        pending: [["approved", "Approve"], ["rejected", "Reject"]],
        approved: [["active", "Mark active"]],
        active: [["completed", "Mark completed"]]
      }[enrolment.status] || [];
      setSelectOptions(statusSelect, allowed.map(([value, label]) => ({ value, label })), "Choose decision");
      statusSelect.required = true;
      const note = element("input");
      note.placeholder = "Optional decision note";
      note.maxLength = 3000;
      const submit = element("button", "subtle-button", "Save");
      submit.type = "submit";
      form.append(statusSelect, note, submit);
      form.addEventListener("submit", async event => {
        event.preventDefault();
        if (!statusSelect.value) return;
        submit.disabled = true;
        try {
          await apiRequest(`/staff/enrolments/${enrolment.id}/status/`, {
            method: "PATCH",
            body: { status: statusSelect.value, decision_note: note.value }
          });
          showAlert("Enrolment decision saved.", true);
          await loadStaffEnrolments();
          loadedViews.delete("overview");
        } catch (error) {
          presentError(error);
          submit.disabled = false;
        }
      });
      actions.append(form);
    } else {
      actions.textContent = "Review permission required";
    }
    row.append(actions);
    body.append(row);
  }
  const filter = document.getElementById("enrolmentStatusFilter");
  if (!filter.dataset.bound) {
    filter.dataset.bound = "true";
    filter.addEventListener("change", () => loadStaffEnrolments().catch(presentError));
  }
}

function siwesTransitions(status) {
  const transitions = {
    submitted: [["under_review", "Under review"], ["awaiting_information", "Request information"], ["approved", "Approve"], ["declined", "Decline"]],
    under_review: [["awaiting_information", "Request information"], ["approved", "Approve"], ["declined", "Decline"]],
    awaiting_information: [["under_review", "Resume review"], ["approved", "Approve"], ["declined", "Decline"]],
    approved: [["placement_assigned", "Mark placement assigned"], ["declined", "Decline"]],
    placement_assigned: [["in_progress", "Mark in progress"], ["declined", "Decline"]],
    in_progress: [["completed", "Mark completed"]]
  };
  return transitions[status] || [];
}

function renderStaffApplications(rows) {
  staffApplications = rows;
  const body = document.getElementById("staffSiwesRows");
  body.replaceChildren();
  if (!rows.length) {
    showEmpty("staffSiwesRows", "staffSiwesEmpty");
    return;
  }
  document.getElementById("staffSiwesEmpty").hidden = true;
  for (const application of rows) {
    const row = element("tr");
    addCell(row, `${application.student_name} · ${application.reference}`);
    addCell(row, `${application.institution} · ${application.course_of_study}`);
    addCell(row, `${displayDate(application.start_date)} – ${displayDate(application.end_date)}`);
    addStatusCell(row, application.status);
    const actionCell = element("td");
    const options = siwesTransitions(application.status);
    if (can("review_siwes") && options.length) {
      const form = element("form", "workforce-action-form");
      const decision = element("select");
      setSelectOptions(decision, options.map(([value, label]) => ({ value, label })), "Choose decision");
      decision.required = true;
      const information = element("input");
      information.placeholder = "Required for information requests";
      information.maxLength = 5000;
      const button = element("button", "subtle-button", "Save");
      button.type = "submit";
      form.append(decision, information, button);
      form.addEventListener("submit", async event => {
        event.preventDefault();
        if (!decision.value) return;
        button.disabled = true;
        const body = { status: decision.value };
        if (decision.value === "awaiting_information") body.information_requested = information.value;
        try {
          await apiRequest(`/staff/siwes/applications/${encodeURIComponent(application.reference)}/status/`, {
            method: "PATCH",
            body
          });
          showAlert("SIWES application updated.", true);
          await loadStaffApplications();
          loadedViews.delete("overview");
        } catch (error) {
          presentError(error);
          button.disabled = false;
        }
      });
      actionCell.append(form);
    } else {
      actionCell.textContent = can("review_siwes") ? "No further status changes" : "Review permission required";
    }
    row.append(actionCell);
    body.append(row);
  }
}

async function loadStaffApplications() {
  const status = document.getElementById("siwesStatusFilter").value;
  const rows = await apiList(`/staff/siwes/applications/${status ? `?status=${encodeURIComponent(status)}` : ""}`);
  renderStaffApplications(rows);
  const filter = document.getElementById("siwesStatusFilter");
  if (!filter.dataset.bound) {
    filter.dataset.bound = "true";
    filter.addEventListener("change", () => loadStaffApplications().catch(presentError));
  }
}

function renderStaffPlacements(rows) {
  const body = document.getElementById("staffPlacementRows");
  body.replaceChildren();
  if (!rows.length) {
    showEmpty("staffPlacementRows", "staffPlacementsEmpty");
    return;
  }
  document.getElementById("staffPlacementsEmpty").hidden = true;
  for (const placement of rows) {
    const row = element("tr");
    addCell(row, `${placement.student_name} · ${placement.application_reference}`);
    const organization = element("input");
    organization.value = placement.organization || "";
    organization.maxLength = 180;
    organization.setAttribute("aria-label", "Organization");
    const role = element("input");
    role.value = placement.role_title || "";
    role.maxLength = 180;
    role.placeholder = "Role title";
    const location = element("input");
    location.value = placement.location || "";
    location.maxLength = 240;
    location.placeholder = "Location";
    const organizationCell = element("td");
    organizationCell.append(organization, role, location);
    const dates = element("td");
    dates.append(element("span", "", `${displayDate(placement.start_date)} – ${displayDate(placement.end_date)}`));
    const supervisor = element("select");
    setSelectOptions(
      supervisor,
      staffSupervisors.map(user => ({ value: user.id, label: displayName(user) })),
      "No supervisor",
      placement.supervisor
    );
    supervisor.disabled = !can("view_students");
    const supervisorCell = element("td");
    supervisorCell.append(supervisor);
    const updateCell = element("td");
    const button = element("button", "subtle-button", "Save");
    button.disabled = !can("change_placements");
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const body = {
          organization: organization.value,
          role_title: role.value,
          location: location.value
        };
        if (can("view_students")) body.supervisor = supervisor.value || null;
        await apiRequest(`/staff/siwes/placements/${placement.id}/`, {
          method: "PATCH",
          body
        });
        showAlert("Placement details updated.", true);
        await loadStaffPlacements();
      } catch (error) {
        presentError(error);
        button.disabled = !can("change_placements");
      }
    });
    updateCell.append(button);
    row.append(organizationCell, dates, supervisorCell, updateCell);
    body.append(row);
  }
}

async function loadStaffPlacements() {
  const [placements, applications] = await Promise.all([
    can("view_placements") ? apiList("/staff/siwes/placements/") : Promise.resolve([]),
    can("view_siwes") ? apiList("/staff/siwes/applications/?status=approved") : Promise.resolve([])
  ]);
  if (can("view_students")) await loadStaffSupervisors();
  staffApplications = applications;
  const formPanel = document.getElementById("placementCreatePanel");
  const canCreate = can("add_placements") && can("view_siwes");
  formPanel.hidden = !canCreate;
  if (canCreate) {
    const approved = staffApplications.filter(application =>
      ["approved", "placement_assigned"].includes(application.status)
    );
    setSelectOptions(
      document.getElementById("placementApplication"),
      approved.map(application => ({
        value: application.reference,
        label: `${application.reference} · ${application.student_name} · ${application.institution}`
      })),
      "Choose an application"
    );
  }
  renderStaffPlacements(placements);
  setupPlacementForm();
}

function setupPlacementForm() {
  const form = document.getElementById("placementForm");
  if (form.dataset.bound) return;
  form.dataset.bound = "true";
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const button = form.querySelector("button");
    button.disabled = true;
    const data = new FormData(form);
    const body = Object.fromEntries(data.entries());
    body.supervisor = body.supervisor ? Number(body.supervisor) : null;
    try {
      await apiRequest("/staff/siwes/placements/", { method: "POST", body });
      form.reset();
      showInline("placementMessage", "Placement assigned.", true);
      showAlert("SIWES placement assigned.", true);
      staffApplications = [];
      await loadStaffPlacements();
    } catch (error) {
      presentError(error, "placementMessage");
    } finally {
      button.disabled = false;
    }
  });
}

async function loadStaffSchedules() {
  const [schedules] = await Promise.all([
    can("view_schedules") ? apiList("/staff/schedules/") : Promise.resolve([]),
    can("view_courses") && !staffCourses.length ? loadStaffCourses() : Promise.resolve([]),
    can("view_students") && !staffSupervisors.length ? loadStaffSupervisors() : Promise.resolve([])
  ]);
  const createPanel = document.getElementById("scheduleCreatePanel");
  createPanel.hidden = !can("add_schedules");
  const form = document.getElementById("scheduleForm");
  if (can("add_schedules") && (!can("view_courses") || !staffCourses.length)) {
    showInline("scheduleMessage", "Course-view access is needed to choose a course.");
    form.querySelector("button").disabled = true;
  } else {
    form.querySelector("button").disabled = !can("add_schedules");
  }
  const body = document.getElementById("staffScheduleRows");
  body.replaceChildren();
  if (!can("view_schedules")) {
    setTableMessage("staffScheduleRows", "Schedule-view permission is not enabled. You can create sessions using the form above.");
  } else if (!schedules.length) {
    showEmpty("staffScheduleRows", "staffSchedulesEmpty");
  } else {
    document.getElementById("staffSchedulesEmpty").hidden = true;
    for (const schedule of schedules) {
      const row = element("tr");
      addCell(row, schedule.course_title);
      addCell(row, schedule.instructor_name || "Unassigned");
      const date = element("td");
      const dateInput = element("input");
      dateInput.type = "date";
      dateInput.value = schedule.date;
      dateInput.setAttribute("aria-label", "Session date");
      date.append(dateInput);
      addCell(row, `${displayTime(schedule.start_time)}–${displayTime(schedule.end_time)}`);
      const location = element("td");
      const locationInput = element("input");
      locationInput.value = schedule.location || "";
      locationInput.maxLength = 240;
      locationInput.setAttribute("aria-label", "Session location");
      location.append(locationInput);
      const action = element("td");
      if (can("change_schedules")) {
        const status = element("select");
        setSelectOptions(status, [
          { value: "scheduled", label: "Scheduled" },
          { value: "completed", label: "Completed" },
          { value: "cancelled", label: "Cancelled" }
        ], "", schedule.status);
        const button = element("button", "subtle-button", "Save");
        button.type = "button";
        button.addEventListener("click", async () => {
          button.disabled = true;
          try {
            await apiRequest(`/staff/schedules/${schedule.id}/`, {
              method: "PATCH",
              body: { date: dateInput.value, location: locationInput.value, status: status.value }
            });
            showAlert("Training schedule updated.", true);
            await loadStaffSchedules();
          } catch (error) {
            presentError(error);
            button.disabled = false;
          }
        });
        action.append(status, button);
      } else {
        action.textContent = "Update permission required";
      }
      row.append(date, location, action);
      body.append(row);
    }
  }
  setupScheduleForm();
}

function setupScheduleForm() {
  const form = document.getElementById("scheduleForm");
  if (form.dataset.bound) return;
  form.dataset.bound = "true";
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!can("add_schedules") || !form.reportValidity()) return;
    const button = form.querySelector("button");
    button.disabled = true;
    const body = Object.fromEntries(new FormData(form).entries());
    body.course = Number(body.course);
    body.instructor = body.instructor ? Number(body.instructor) : null;
    try {
      await apiRequest("/staff/schedules/", { method: "POST", body });
      form.reset();
      showInline("scheduleMessage", "Session created.", true);
      showAlert("Training session created.", true);
      await loadStaffSchedules();
    } catch (error) {
      presentError(error, "scheduleMessage");
    } finally {
      button.disabled = false;
    }
  });
}

function renderReports(reports) {
  const container = document.getElementById("staffReportCards");
  container.replaceChildren();
  const sections = {
    enrolments_by_status: "Enrolments by status",
    programme_participation: "Programme participation",
    siwes_by_status: "SIWES applications by status",
    attendance_by_status: "Attendance by status",
    upcoming_sessions_by_programme: "Upcoming sessions by programme"
  };
  const entries = Object.entries(reports);
  document.getElementById("staffReportsEmpty").hidden = entries.length > 0;
  for (const [key, rows] of entries) {
    const card = element("article", "training-card");
    card.append(element("h3", "", sections[key] || key.replaceAll("_", " ")));
    if (!rows.length) {
      card.append(element("p", "", "No records are available."));
    } else {
      const list = element("ul", "report-list");
      for (const row of rows) {
        const label = row.status || row.course__programme__title || "Other";
        const count = row.total;
        list.append(element("li", "", `${statusLabel(label)} · ${count}`));
      }
      card.append(list);
    }
    container.append(card);
  }
}

async function loadStaffReports() {
  renderReports(await apiRequest("/staff/reports/"));
}

async function initializeWorkforcePortal() {
  setupNavigation();
  setupLogout();
  try {
    currentUser = await apiRequest("/auth/me/");
    if (currentUser.role !== workforceRole) {
      window.location.replace(navigateToRole(currentUser.role));
      return;
    }
    setAccountHeader(currentUser);
    setupAccountForms();
    if (workforceRole === "instructor") {
      await loadInstructorDashboard();
    } else {
      await loadStaffDashboard();
    }
  } catch (error) {
    if (error.status === 401 || error.status === 403) {
      window.location.replace("login.html?expired=1");
      return;
    }
    showAlert("We could not load your workspace. Check your connection and try again.");
  }
}

initializeWorkforcePortal();
