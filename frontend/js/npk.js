/**
 * AgriNova - NPK Future Module Logic
 * Manages the Future Architecture Display and Hardware Reservation
 */

const npkModule = {
  status: 'FUTURE_RESERVED',
  isHardwareConnected: false,

  showModal() {
    const modal = document.getElementById('npk-modal');
    if (modal) {
      modal.style.display = 'flex';
    }
  },

  closeModal() {
    const modal = document.getElementById('npk-modal');
    if (modal) {
      modal.style.display = 'none';
    }
  }
};

window.npkModule = npkModule;
