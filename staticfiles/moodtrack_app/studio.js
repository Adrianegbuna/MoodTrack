const menu = document.querySelector('.account details');
document.addEventListener('click', event => {
  if (menu && !menu.contains(event.target)) menu.open = false;
});
document.addEventListener('keydown', event => {
  if (menu && event.key === 'Escape') menu.open = false;
});
document.querySelectorAll('nav a').forEach(link => {
  if (link.pathname === location.pathname) link.setAttribute('aria-current', 'page');
});
document.querySelectorAll('[data-report]').forEach(button => {
  button.onclick = () => {
    const dialog = document.querySelector('#report');
    const fields = dialog.querySelector('form').elements;
    fields.post_id.value = button.dataset.report ? '' : dialog.dataset.post;
    fields.comment_id.value = button.dataset.report;
    dialog.showModal();
  };
});
document.querySelectorAll('.reactions').forEach(row => {
  const buttons = row.querySelectorAll('button');
  const status = row.querySelector('small');
  buttons.forEach(button => button.onclick = async () => {
    const token = row.querySelector('input');
    if (!token) {
      location.href = document.querySelector('.account a').href + '?next=' + encodeURIComponent(location.pathname + location.search);
      return;
    }
    buttons.forEach(b => b.disabled = true);
    status.textContent = '';
    try {
      const response = await fetch(button.dataset.action, {method:'POST', headers:{'X-CSRFToken': token.value}});
      if (response.redirected) { location.href = response.url; return; }
      if (!response.ok) throw Error();
      const data = await response.json();
      buttons[0].querySelector('span').textContent = data.likes;
      buttons[1].querySelector('span').textContent = data.dislikes;
    } catch {
      status.textContent = 'Could not save. Please try again.';
    } finally { buttons.forEach(b => b.disabled = false); }
  });
});
const upload = document.querySelector('#id_image');
if (upload) {
  const photo = document.querySelector('.identity img');
  const original = photo.src;
  let preview;
  upload.onchange = () => {
    if (preview) URL.revokeObjectURL(preview);
    preview = upload.files.length ? URL.createObjectURL(upload.files[0]) : null;
    photo.hidden = false;
    photo.src = preview || original;
  };
}
