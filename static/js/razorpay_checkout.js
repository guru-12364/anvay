(function () {
  window.initAnvayCheckout = function (config) {
    const payBtn = document.getElementById('anvayPayNowBtn');
    const methodInputs = document.querySelectorAll('input[name="pay_method"]');
    const modalEl = document.getElementById('anvayRazorpayModal');
    const bsModal = modalEl ? new bootstrap.Modal(modalEl) : null;

    if (!payBtn || !modalEl || !bsModal) return;

    let activeOrderData = null;

    function getSelectedMethod() {
      const checked = document.querySelector('input[name="pay_method"]:checked');
      return checked ? checked.value : 'UPI';
    }

    function syncMethodPanels(method) {
      document.querySelectorAll('.rzp-method-panel').forEach((el) => el.classList.add('d-none'));
      const activePanel = document.getElementById(`rzpPanel_${method}`);
      if (activePanel) activePanel.classList.remove('d-none');
    }

    methodInputs.forEach((radio) => {
      radio.addEventListener('change', () => syncMethodPanels(radio.value));
    });

    payBtn.addEventListener('click', async () => {
      const selectedMethod = getSelectedMethod();
      payBtn.disabled = true;
      payBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Initializing Checkout...';

      try {
        const resp = await fetch('/payments/create-razorpay-order/', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken'),
          },
          body: JSON.stringify({ order_id: config.orderId || null }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          alert(data.error || 'Could not initialize payment.');
          return;
        }
        activeOrderData = data;

        if (!data.simulated && data.callback_url) {
          // Show 3D rolling coin stage for 2 seconds, then redirect top-level window to Razorpay Hosted Checkout
          const form = document.createElement('form');
          form.method = 'POST';
          form.action = 'https://api.razorpay.com/v1/checkout/embedded';
          const fields = {
            key_id: data.key_id,
            amount: String(data.amount),
            order_id: data.razorpay_order_id,
            name: 'Anvay Nursery & Gardens',
            description: config.description || 'Plant & Gardening Order',
            'prefill[name]': config.customerName || '',
            'prefill[email]': config.customerEmail || '',
            'prefill[contact]': (config.customerPhone || '').replace(/\s+/g, ''),
            callback_url: data.callback_url,
            cancel_url: window.location.href,
          };
          Object.entries(fields).forEach(([k, v]) => {
            const inp = document.createElement('input');
            inp.type = 'hidden';
            inp.name = k;
            inp.value = v;
            form.appendChild(inp);
          });
          document.body.appendChild(form);
          const coinStage = document.getElementById('payOrderCoinStage');
          const secEl = document.getElementById('payOrderCountdownSec');
          if (coinStage) {
            coinStage.classList.remove('d-none');
            payBtn.classList.add('d-none');
            let rem = 2;
            const t = setInterval(() => {
              rem -= 1;
              if (secEl) secEl.textContent = Math.max(rem, 0);
              if (rem <= 0) {
                clearInterval(t);
                form.submit();
              }
            }, 1000);
          } else {
            form.submit();
          }
          return;
        } else if (!data.simulated && window.Razorpay) {
          const rzpMethodMap = { UPI: 'upi', Card: 'card', NetBanking: 'netbanking', Wallet: 'wallet' };
          const rzpOpts = {
            key: data.key_id,
            amount: data.amount,
            currency: data.currency,
            name: 'Anvay Nursery & Gardens',
            description: config.description || 'Plant & Gardening Order',
            order_id: data.razorpay_order_id,
            prefill: {
              name: config.customerName || '',
              email: config.customerEmail || '',
              contact: (config.customerPhone || '').replace(/\s+/g, ''),
              method: rzpMethodMap[selectedMethod] || 'upi',
            },
            theme: { color: '#2d6a4f' },
          };
          if (data.callback_url) {
            rzpOpts.callback_url = data.callback_url;
            rzpOpts.redirect = true;
          } else {
            rzpOpts.handler = async function (response) {
              await finalizePayment({
                pay_method: selectedMethod,
                method_detail: `${selectedMethod} via Razorpay`,
                razorpay_order_id: response.razorpay_order_id,
                razorpay_payment_id: response.razorpay_payment_id,
                razorpay_signature: response.razorpay_signature,
                is_simulated: false,
                order_id: config.orderId || null,
              });
            };
          }
          const rzp = new window.Razorpay(rzpOpts);
          rzp.on('payment.failed', function (response) {
            const errMsg = response.error && response.error.description
              ? response.error.description
              : 'Payment authorization failed. Please try again.';
            alert(`Razorpay Payment Failed: ${errMsg}`);
          });
          rzp.open();
        } else {
          document.getElementById('rzpSimOrderId').textContent = data.razorpay_order_id;
          document.getElementById('rzpSimAmount').textContent = `₹${(data.amount / 100).toFixed(2)}`;
          const modalSelect = document.getElementById('rzpModalMethodSelect');
          if (modalSelect) modalSelect.value = selectedMethod;
          syncMethodPanels(selectedMethod);
          bsModal.show();
        }
      } catch (err) {
        alert('Network error starting checkout.');
      } finally {
        payBtn.disabled = false;
        payBtn.innerHTML = config.buttonLabel || '<i class="bi bi-shield-lock me-2"></i>Pay & Place Order';
      }
    });

    const modalMethodSelect = document.getElementById('rzpModalMethodSelect');
    if (modalMethodSelect) {
      modalMethodSelect.addEventListener('change', (e) => syncMethodPanels(e.target.value));
    }

    const confirmSimBtn = document.getElementById('rzpConfirmSimulatedPayBtn');
    if (confirmSimBtn) {
      confirmSimBtn.addEventListener('click', async () => {
        const method = modalMethodSelect ? modalMethodSelect.value : getSelectedMethod();
        let detail = '';
        const errBox = document.getElementById('rzpSimError');
        errBox.classList.add('d-none');

        if (method === 'UPI') {
          const vpa = document.getElementById('rzpUpiId').value.trim();
          if (!vpa || !vpa.includes('@')) {
            errBox.textContent = 'Please enter a valid UPI ID (e.g. name@okaxis or success@razorpay).';
            errBox.classList.remove('d-none');
            return;
          }
          detail = `UPI (${vpa})`;
        } else if (method === 'Card') {
          const cardNo = document.getElementById('rzpCardNumber').value.replace(/\s+/g, '');
          const exp = document.getElementById('rzpCardExpiry').value.trim();
          const cvv = document.getElementById('rzpCardCvv').value.trim();
          if (cardNo.length < 12 || !exp || cvv.length < 3) {
            errBox.textContent = 'Please enter valid test card number, expiry (MM/YY), and CVV.';
            errBox.classList.remove('d-none');
            return;
          }
          detail = `Card ending •••• ${cardNo.slice(-4)}`;
        } else {
          const bank = document.getElementById('rzpBankSelect').value;
          if (!bank) {
            errBox.textContent = 'Please select your bank for Net Banking.';
            errBox.classList.remove('d-none');
            return;
          }
          detail = `Net Banking (${bank})`;
        }

        confirmSimBtn.disabled = true;
        confirmSimBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Authorizing...';

        await finalizePayment({
          pay_method: method,
          method_detail: detail,
          razorpay_order_id: activeOrderData ? activeOrderData.razorpay_order_id : '',
          razorpay_payment_id: 'pay_sim_' + Math.random().toString(36).substring(2, 10),
          razorpay_signature: 'sim_verified',
          is_simulated: true,
          order_id: config.orderId || null,
        });

        confirmSimBtn.disabled = false;
        confirmSimBtn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Authorize Test Payment';
      });
    }

    async function finalizePayment(payload) {
      try {
        const resp = await fetch('/payments/complete/', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken'),
          },
          body: JSON.stringify(payload),
        });
        const result = await resp.json();
        if (resp.ok && result.success) {
          window.location.href = result.redirect_url;
        } else {
          const errBox = document.getElementById('rzpSimError');
          if (errBox) {
            errBox.textContent = result.error || 'Payment failed.';
            errBox.classList.remove('d-none');
          } else {
            alert(result.error || 'Payment failed.');
          }
        }
      } catch (err) {
        alert('Error completing payment.');
      }
    }
  };
})();
