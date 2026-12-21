export type FilmingParcel = {
  id: string; room_code: string; locker_id: string; size: string;
  status: 'DEPOSITING' | 'STORED' | 'PICKUP_PENDING' | 'COMPLETED';
  pickup_code: string;
};
export type FilmingSnapshot = {
  demo_mode: true; simulated: true; busy: boolean;
  central_connected: boolean; mqtt_connected: boolean;
  lockers: { id: string; size: string; state: string; door: string }[];
  parcels: FilmingParcel[];
  notifications: { id: string; title: string; locker_id: string }[];
};

export function createFilmingClient(baseUrl: string) {
  const url = new URL(baseUrl);
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash || url.pathname !== '/') {
    throw new Error('Địa chỉ server demo phải là http(s)://máy:8010, không kèm đường dẫn.');
  }
  const origin = url.origin;
  async function request() {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      const response = await fetch(`${origin}/demo/state`, {
        method: 'GET',
        headers: { Accept: 'application/json' },
        credentials: 'omit', redirect: 'error', cache: 'no-store', signal: controller.signal,
      });
      if (!response.ok) throw new Error('Chưa kết nối được server demo.');
      return await response.json();
    } finally { clearTimeout(timeout); }
  }
  return {
    async state(): Promise<FilmingSnapshot> {
      const data = await request();
      if (data.demo_mode !== true || data.simulated !== true || !Array.isArray(data.parcels)
        || !Array.isArray(data.lockers) || !Array.isArray(data.notifications)) {
        throw new Error('Địa chỉ này không phải server quay demo.');
      }
      return data;
    },
  };
}
