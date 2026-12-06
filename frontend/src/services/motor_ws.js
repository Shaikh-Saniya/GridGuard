export class MotorWebSocket {
  constructor(motorId, source, onMessage) {
    this.motorId = motorId;
    this.source = source;
    this.onMessage = onMessage;
    this.socket = null;
    this.reconnectTimer = null;
  }

  connect() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${protocol}//${window.location.host}/ws/motor?motor_id=${encodeURIComponent(this.motorId)}&source=${encodeURIComponent(this.source)}`;
    this.socket = new WebSocket(url);
    this.socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      this.onMessage(payload);
    };
    this.socket.onclose = () => {
      this.reconnectTimer = setTimeout(() => this.connect(), 3000);
    };
  }

  disconnect() {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.socket) this.socket.close();
  }
}
