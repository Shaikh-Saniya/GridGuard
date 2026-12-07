export class MotorWebSocket {
  constructor(motorId, source, onMessage) {
    this.motorId = motorId;
    this.source = source;
    this.onMessage = onMessage;
    this.socket = null;
    this.reconnectTimer = null;
    this.disconnected = false;
  }

  connect() {
    if (this.disconnected || this.socket?.readyState === WebSocket.OPEN || this.socket?.readyState === WebSocket.CONNECTING) {
      return;
    }
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${protocol}//${window.location.host}/ws/motor?motor_id=${encodeURIComponent(this.motorId)}&source=${encodeURIComponent(this.source)}`;
    this.socket = new WebSocket(url);
    this.socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      this.onMessage(payload);
    };
    this.socket.onclose = () => {
      this.socket = null;
      if (!this.disconnected) {
        this.reconnectTimer = setTimeout(() => {
          this.reconnectTimer = null;
          this.connect();
        }, 3000);
      }
    };
  }

  disconnect() {
    this.disconnected = true;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
    if (this.socket) this.socket.close();
  }
}
