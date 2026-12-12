function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === name + '=') {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  if (meta && meta.content && meta.content !== 'NOTPROVIDED') {
    return meta.content;
  }
  return getCookie('csrftoken') || '';
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('form.needs-validation').forEach((vForm) => {
    vForm.addEventListener('submit', (e) => {
      const submitter = e.submitter;
      if (submitter && submitter.hasAttribute('formnovalidate')) {
        return;
      }
      if (!vForm.checkValidity()) {
        e.preventDefault();
        e.stopPropagation();
        vForm.reportValidity();
      }
      vForm.classList.add('was-validated');
    });
  });

  const fab = document.getElementById('anvayChatbotFab');
  const drawer = document.getElementById('anvayChatbotDrawer');
  const closeBtn = document.getElementById('anvayChatbotClose');
  const form = document.getElementById('anvayWidgetForm');
  const messagesBox = document.getElementById('anvayWidgetMessages');
  const msgInput = document.getElementById('anvayWidgetMessage');
  const imgInput = document.getElementById('anvayWidgetImage');
  const imgLabel = document.getElementById('anvayWidgetImageName');

  if (!fab || !drawer) return;

  fab.addEventListener('click', () => {
    drawer.classList.toggle('open');
    if (drawer.classList.contains('open') && msgInput) {
      msgInput.focus();
    }
  });

  if (closeBtn) {
    closeBtn.addEventListener('click', () => drawer.classList.remove('open'));
  }

  if (imgInput && imgLabel) {
    imgInput.addEventListener('change', () => {
      imgLabel.textContent = imgInput.files.length ? imgInput.files[0].name : '';
    });
  }

  if (form) {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const text = msgInput.value.trim();
      const file = imgInput && imgInput.files.length ? imgInput.files[0] : null;
      if (!text && !file) return;
      if (text.length > 500) {
        const botBubble = document.createElement('div');
        botBubble.className = 'chat-bubble bot';
        botBubble.textContent = 'Please keep your message within 500 characters.';
        messagesBox.appendChild(botBubble);
        messagesBox.scrollTop = messagesBox.scrollHeight;
        return;
      }
      if (file && file.size > 5 * 1024 * 1024) {
        const botBubble = document.createElement('div');
        botBubble.className = 'chat-bubble bot';
        botBubble.textContent = 'Image file size must not exceed 5 MB.';
        messagesBox.appendChild(botBubble);
        messagesBox.scrollTop = messagesBox.scrollHeight;
        return;
      }

      const userBubble = document.createElement('div');
      userBubble.className = 'chat-bubble user';
      userBubble.textContent = text || `[Photo: ${file.name}]`;
      messagesBox.appendChild(userBubble);
      messagesBox.scrollTop = messagesBox.scrollHeight;

      const formData = new FormData();
      formData.append('message', text);
      if (file) formData.append('image', file);

      msgInput.value = '';
      if (imgInput) imgInput.value = '';
      if (imgLabel) imgLabel.textContent = '';

      try {
        const resp = await fetch('/chatbot/ask/', {
          method: 'POST',
          headers: { 'X-CSRFToken': getCsrfToken() },
          body: formData,
        });
        const data = await resp.json();
        if (data.image_url) {
          const img = document.createElement('img');
          img.src = data.image_url;
          img.className = 'rounded d-block mb-1';
          img.style.maxWidth = '130px';
          userBubble.prepend(img);
        }
        const botBubble = document.createElement('div');
        botBubble.className = 'chat-bubble bot';
        botBubble.textContent = data.reply || data.error || 'Could not process query.';
        if (Array.isArray(data.suggestions) && data.suggestions.length) {
          const linksWrap = document.createElement('div');
          linksWrap.className = 'mt-2 d-flex flex-wrap gap-1';
          data.suggestions.forEach((item) => {
            const a = document.createElement('a');
            a.href = item.url;
            a.className = 'badge text-bg-success text-decoration-none';
            a.textContent = `${item.name} (₹${item.price})`;
            linksWrap.appendChild(a);
          });
          botBubble.appendChild(linksWrap);
        }
        messagesBox.appendChild(botBubble);
      } catch (err) {
        const botBubble = document.createElement('div');
        botBubble.className = 'chat-bubble bot';
        botBubble.textContent = 'Connection error. Please try again.';
        messagesBox.appendChild(botBubble);
      }
      messagesBox.scrollTop = messagesBox.scrollHeight;
    });
  }
});
