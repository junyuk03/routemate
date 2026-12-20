import { useEffect, useRef, useState } from 'react';

const DEFAULT_LAT = '37.29667';
const DEFAULT_LON = '126.83559';

export default function App() {
  const [token, setToken] = useState('local-dev-token');
  const [authStatus, setAuthStatus] = useState('');
  const [notice, setNotice] = useState('');

  const [lat, setLat] = useState(DEFAULT_LAT);
  const [lon, setLon] = useState(DEFAULT_LON);
  const [radius, setRadius] = useState(2000);
  const [engine, setEngine] = useState('valkey');
  const [searchMeta, setSearchMeta] = useState(null);
  const [compareRows, setCompareRows] = useState([]);
  const [parties, setParties] = useState([]);
  const [selectedParty, setSelectedParty] = useState(null);

  const [title, setTitle] = useState('');
  const [partyType, setPartyType] = useState('DELIVERY');
  const [hostName, setHostName] = useState('junhyuk');
  const [pickupLabel, setPickupLabel] = useState('기숙사 정문');
  const [minOrder, setMinOrder] = useState(15000);
  const [maxMembers, setMaxMembers] = useState(4);

  const [messages, setMessages] = useState([]);
  const [senderName, setSenderName] = useState('junhyuk');
  const [chatText, setChatText] = useState('');
  const [wsStatus, setWsStatus] = useState('disconnected');
  const wsRef = useRef(null);

  const [settlements, setSettlements] = useState([]);
  const [memberName, setMemberName] = useState('');
  const [amount, setAmount] = useState(10000);

  async function searchParties(targetEngine = engine, targetRadius = radius) {
    setNotice('');
    try {
      const qs = new URLSearchParams({
        lat: String(lat),
        lon: String(lon),
        radius_m: String(targetRadius),
        engine: targetEngine,
      });
      const res = await fetch(`/api/parties/search?${qs.toString()}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setParties(data.items);
      setSearchMeta({
        engine: data.engine,
        elapsed: data.query_elapsed_ms,
        count: data.count,
        radius: data.radius_m,
      });
      if (data.items.length > 0 && !selectedParty) {
        setSelectedParty(data.items[0]);
      }
      return data;
    } catch (err) {
      setNotice(`조회 실패: ${err.message}`);
      return null;
    }
  }

  async function compareEngines() {
    const p = await searchParties('postgis', radius);
    const v = await searchParties('valkey', radius);
    if (p && v) {
      setEngine('valkey');
      setCompareRows([
        { engine: 'postgis', elapsed: p.query_elapsed_ms, count: p.count },
        { engine: 'valkey', elapsed: v.query_elapsed_ms, count: v.count },
      ]);
    }
  }

  async function checkAuth() {
    try {
      const res = await fetch('/api/me', {
        headers: { Authorization: `Bearer ${token.trim()}` },
      });
      if (!res.ok) {
        setAuthStatus(`실패 (${res.status})`);
        return;
      }
      const data = await res.json();
      setAuthStatus(`인증됨 (${data.user})`);
    } catch (err) {
      setAuthStatus(`오류 (${err.message})`);
    }
  }

  async function createParty(e) {
    e.preventDefault();
    if (!title.trim()) {
      setNotice('파티 제목을 입력하세요.');
      return;
    }
    try {
      const res = await fetch('/api/parties', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: title.trim(),
          party_type: partyType,
          host_name: hostName.trim() || 'anon',
          min_order_amount: Number(minOrder) || 0,
          max_members: Number(maxMembers) || 4,
          pickup_label: pickupLabel.trim() || '픽업 거점',
          lat: Number(lat),
          lon: Number(lon),
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const created = await res.json();
      setTitle('');
      setNotice(`파티 생성 완료: ${created.title}`);
      await searchParties(engine, radius);
      setSelectedParty(created);
    } catch (err) {
      setNotice(`파티 생성 실패: ${err.message}`);
    }
  }

  async function loadPartyDetails(partyId) {
    try {
      const [msgRes, stRes] = await Promise.all([
        fetch(`/api/parties/${partyId}/messages`),
        fetch(`/api/parties/${partyId}/settlements`),
      ]);
      if (msgRes.ok) setMessages(await msgRes.json());
      if (stRes.ok) setSettlements(await stRes.json());
    } catch (err) {
      setNotice(`상세 조회 실패: ${err.message}`);
    }
  }

  async function addSettlement(e) {
    e.preventDefault();
    if (!selectedParty || !memberName.trim()) return;
    try {
      const res = await fetch(`/api/parties/${selectedParty.id}/settlements`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          member_name: memberName.trim(),
          amount: Number(amount) || 0,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const row = await res.json();
      setSettlements((prev) => [...prev, row]);
      setMemberName('');
    } catch (err) {
      setNotice(`정산 추가 실패: ${err.message}`);
    }
  }

  async function toggleSettlement(row) {
    try {
      const res = await fetch(`/api/settlements/${row.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_paid: !row.is_paid }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const updated = await res.json();
      setSettlements((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
    } catch (err) {
      setNotice(`정산 상태 변경 실패: ${err.message}`);
    }
  }

  function sendChat(e) {
    e.preventDefault();
    if (!chatText.trim() || !wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
    wsRef.current.send(
      JSON.stringify({
        sender_name: senderName.trim() || 'anon',
        content: chatText.trim(),
      }),
    );
    setChatText('');
  }

  useEffect(() => {
    searchParties('valkey', 2000);
  }, []);

  useEffect(() => {
    if (!selectedParty?.id) return undefined;
    let cancelled = false;
    setMessages([]);
    setSettlements([]);
    loadPartyDetails(selectedParty.id);

    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/${selectedParty.id}`);
    wsRef.current = ws;
    ws.onopen = () => { if (!cancelled) setWsStatus('connected'); };
    ws.onclose = () => { if (!cancelled) setWsStatus('disconnected'); };
    ws.onerror = () => { if (!cancelled) setWsStatus('error'); };
    ws.onmessage = (event) => {
      if (cancelled) return;
      const msg = JSON.parse(event.data);
      setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
    };

    return () => {
      cancelled = true;
      ws.close();
      if (wsRef.current === ws) wsRef.current = null;
    };
  }, [selectedParty?.id]);

  return (
    <div className="wrap">
      <header>
        <div>
          <h1>RouteMate</h1>
          <div className="sub">실시간 반경 탐색 · WebSocket 파티 채팅 · 1/N 정산</div>
        </div>
        <div className="row" style={{ marginBottom: 0 }}>
          <input
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Bearer 토큰"
            style={{ width: 170 }}
          />
          <button type="button" className="secondary" onClick={checkAuth}>인증 확인</button>
          {authStatus && (
            <span className={`badge ${authStatus.startsWith('인증됨') ? 'ok' : 'err'}`}>
              {authStatus}
            </span>
          )}
        </div>
      </header>

      {notice && <div className="notice">{notice}</div>}

      <div className="grid">
        <div>
          <section className="card">
            <h2>1. 반경 탐색 (500m ~ 2km)</h2>
            <div className="row">
              <input value={lat} onChange={(e) => setLat(e.target.value)} style={{ width: 105 }} placeholder="위도" />
              <input value={lon} onChange={(e) => setLon(e.target.value)} style={{ width: 105 }} placeholder="경도" />
              <select value={radius} onChange={(e) => setRadius(Number(e.target.value))}>
                <option value={500}>500m</option>
                <option value={1000}>1,000m</option>
                <option value={1500}>1,500m</option>
                <option value={2000}>2,000m</option>
              </select>
              <select value={engine} onChange={(e) => setEngine(e.target.value)}>
                <option value="valkey">Valkey (GEOSEARCH)</option>
                <option value="postgis">PostGIS (ST_DWithin)</option>
              </select>
            </div>
            <div className="row">
              <button type="button" onClick={() => searchParties(engine, radius)}>탐색</button>
              <button type="button" className="secondary" onClick={compareEngines}>PostGIS vs Valkey 비교</button>
            </div>
            {searchMeta && (
              <div className="sub">
                엔진: <strong>{searchMeta.engine}</strong> / 반경: {searchMeta.radius}m / 결과: {searchMeta.count}건 / 서버 조회: <strong>{searchMeta.elapsed} ms</strong>
              </div>
            )}
            {compareRows.length > 0 && (
              <table>
                <thead>
                  <tr><th>엔진</th><th>반경(m)</th><th>건수</th><th>응답 시간(ms)</th></tr>
                </thead>
                <tbody>
                  {compareRows.map((r) => (
                    <tr key={r.engine}>
                      <td>{r.engine}</td><td>{radius}</td><td>{r.count}</td><td>{r.elapsed}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <div style={{ marginTop: 10 }}>
              {parties.map((p) => (
                <div
                  key={p.id}
                  className={`party-item ${selectedParty?.id === p.id ? 'active' : ''}`}
                  onClick={() => setSelectedParty(p)}
                >
                  <div className="row" style={{ marginBottom: 2, justifyContent: 'space-between' }}>
                    <strong>{p.title}</strong>
                    <span className={`badge ${p.party_type === 'CARPOOL' ? 'carpool' : ''}`}>
                      {p.party_type}
                    </span>
                  </div>
                  <div className="party-meta">
                    {p.pickup_label} · 거리 {p.distance_m ?? '-'}m · 방장 {p.host_name} · 최소주문 {p.min_order_amount}원 · 최대 {p.max_members}명
                  </div>
                </div>
              ))}
              {parties.length === 0 && <div className="sub">조건 내 활성 파티가 없습니다.</div>}
            </div>
          </section>

          <section className="card">
            <h2>2. 새 파티 생성</h2>
            <form onSubmit={createParty}>
              <div className="row">
                <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="파티 제목" style={{ flex: 1, minWidth: 160 }} />
                <select value={partyType} onChange={(e) => setPartyType(e.target.value)}>
                  <option value="DELIVERY">DELIVERY</option>
                  <option value="CARPOOL">CARPOOL</option>
                </select>
              </div>
              <div className="row">
                <input value={hostName} onChange={(e) => setHostName(e.target.value)} placeholder="방장" style={{ width: 90 }} />
                <input value={pickupLabel} onChange={(e) => setPickupLabel(e.target.value)} placeholder="픽업 거점" style={{ flex: 1, minWidth: 120 }} />
                <input type="number" value={minOrder} onChange={(e) => setMinOrder(e.target.value)} placeholder="최소금액" style={{ width: 95 }} />
                <input type="number" value={maxMembers} onChange={(e) => setMaxMembers(e.target.value)} min={2} max={10} style={{ width: 65 }} />
                <button type="submit">생성</button>
              </div>
            </form>
          </section>
        </div>

        <div>
          <section className="card">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <h2 style={{ margin: 0 }}>3. 실시간 채팅</h2>
              <span className={`badge ${wsStatus === 'connected' ? 'ok' : 'err'}`}>
                WS: {wsStatus}
              </span>
            </div>
            <div className="sub" style={{ marginBottom: 8 }}>
              선택 파티: {selectedParty ? selectedParty.title : '없음'}
            </div>
            <div className="chat-box">
              {messages.map((m) => (
                <div key={m.id} className="msg">
                  <strong>{m.sender_name}:</strong> {m.content}
                </div>
              ))}
              {messages.length === 0 && <div className="sub">메시지가 없습니다.</div>}
            </div>
            <form onSubmit={sendChat} className="row" style={{ marginBottom: 0 }}>
              <input value={senderName} onChange={(e) => setSenderName(e.target.value)} placeholder="닉네임" style={{ width: 90 }} />
              <input value={chatText} onChange={(e) => setChatText(e.target.value)} placeholder="메시지 입력" style={{ flex: 1 }} />
              <button type="submit" disabled={!selectedParty || wsStatus !== 'connected'}>전송</button>
            </form>
          </section>

          <section className="card">
            <h2>4. 1/N 정산 완료 체크</h2>
            <form onSubmit={addSettlement} className="row">
              <input value={memberName} onChange={(e) => setMemberName(e.target.value)} placeholder="참여자" style={{ flex: 1 }} />
              <input type="number" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="금액" style={{ width: 100 }} />
              <button type="submit" disabled={!selectedParty}>추가</button>
            </form>
            {settlements.map((s) => (
              <div key={s.id} className="settlement-row">
                <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                  <input type="checkbox" checked={s.is_paid} onChange={() => toggleSettlement(s)} />
                  <span>{s.member_name}</span>
                </label>
                <span>
                  {s.amount.toLocaleString()}원 · {s.is_paid ? '완료' : '미정산'}
                </span>
              </div>
            ))}
            {settlements.length === 0 && <div className="sub">등록된 정산 항목이 없습니다.</div>}
          </section>

          <section className="card">
            <h2>5. 지오펜스(100m) 알림</h2>
            <div className="sub">
              로컬 검증은 <code>python3 scripts/simulate_gps.py</code>로 확인하며, 다음 단계(Phase B)에서 도쿄 리전(<code>ap-northeast-1</code>) Amazon Location Service → EventBridge → Lambda → SNS 이메일 알림으로 연결합니다.
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
