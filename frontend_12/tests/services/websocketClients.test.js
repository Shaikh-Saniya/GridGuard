import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TelemetryWebSocket } from '../../src/services/websocketClient';
import { MotorWebSocket } from '../../src/features/motor/services/motorWebSocket';

class MockWebSocket {
  static OPEN = 1;
  static CONNECTING = 0;
  static instances = [];

  constructor(url) {
    this.url = url;
    this.readyState = MockWebSocket.CONNECTING;
    MockWebSocket.instances.push(this);
  }

  close() {
    this.readyState = 3;
    this.onclose?.();
  }
}

describe('frontend_12 WebSocket lifecycle', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    MockWebSocket.instances = [];
    vi.stubGlobal('window', { location: { protocol: 'http:', host: 'localhost' } });
    vi.stubGlobal('WebSocket', MockWebSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('does not reconnect after an intentional disconnect', async () => {
    const clients = [
      new TelemetryWebSocket('TX-101', vi.fn()),
      new MotorWebSocket('motor-A', 'LIVE', vi.fn()),
    ];

    clients.forEach((client) => {
      client.connect();
      client.disconnect();
    });
    await vi.advanceTimersByTimeAsync(5000);

    expect(MockWebSocket.instances).toHaveLength(2);
  });

  it('reconnects after an unexpected server close', async () => {
    const clients = [
      new TelemetryWebSocket('TX-101', vi.fn()),
      new MotorWebSocket('motor-A', 'LIVE', vi.fn()),
    ];

    clients.forEach((client) => client.connect());
    MockWebSocket.instances.forEach((socket) => socket.onclose());
    await vi.advanceTimersByTimeAsync(5000);

    expect(MockWebSocket.instances).toHaveLength(4);
    clients.forEach((client) => client.disconnect());
  });
});
