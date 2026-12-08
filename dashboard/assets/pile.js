/* 「整理风格」托盘里那堆软件图标：一点点物理——重力、互相挤开、碰到东西有摩擦，中间平两边往上翘的碗，所以会堆成一座小山。
   按模拟的步数一个个丢进来（不按时间），帧率高低堆出来都一样；全停了就不再每帧算（省电）。
   搜的时候这堆先藏起来（搜到的在网格里，styles.js），清空搜索再露出来。坐标都是托盘 .sv-pile 里的 */
const Pile = (() => {
  const R = 27;                                   // 图标半径（54px）
  const hash = s => { let h = 7; for (const c of s) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; };
  const P = {
    R, hash, el: null, W: 0, H: 0, bodies: [], queue: [], k: 0, idle: 0, calm: 0, on: false, SLOPE: .12, FLAT: 150,

    init(el) { this.el = el; new ResizeObserver(() => this.measure()).observe(el); this.measure(); },
    measure() { this.W = this.el.clientWidth; this.H = this.el.clientHeight; this.wake(); },
    side(x) { return Math.abs(x - this.W / 2) > this.FLAT; },
    floor(x) { return this.H - 12 - Math.max(0, Math.abs(x - this.W / 2) - this.FLAT) * this.SLOPE; },
    local(cx, cy) { const r = this.el.getBoundingClientRect(); return [cx - r.left, cy - r.top]; },

    /* 放进来一个：x, y 是中心，vx, vy 初速度（px/步）；el 是图标按钮 */
    add(key, el, x, y, vx = 0, vy = 0) {
      this.remove(key);
      const b = { key, el, x, y, px: x - vx, py: y - vy, a: 0, rest: (hash(key) % 29 - 14) / 60 };
      this.bodies.push(b);
      if (el.parentNode !== this.el) this.el.append(el);
      el.style.removeProperty('--t');
      this.draw(b); this.wake();
      return b;
    },
    drop(key, el, where) { this.queue.push([key, el, where]); this.wake(); },     // where() 到时候再算掉在哪
    remove(key) {
      this.queue = this.queue.filter(q => q[0] !== key);
      const i = this.bodies.findIndex(b => b.key === key); if (i >= 0) this.bodies.splice(i, 1);
      this.wake();
    },
    body(key) { return this.bodies.find(b => b.key === key); },
    clear() { this.bodies = []; this.queue = []; },

    wake() { this.idle = this.calm = 0; if (!this.on && this.el) { this.on = true; requestAnimationFrame(() => this.tick()); } },
    tick() {
      if (!this.W) { this.on = false; return; }                // 藏着（没打开整理风格）：不算
      for (let s = 0; s < 2; s++) this.step();
      this.bodies.forEach(b => this.draw(b));
      const v = b => Math.abs(b.x - b.px) + Math.abs(b.y - b.py);
      const moving = this.queue.length || this.bodies.some(b => v(b) > .08);
      this.idle = moving ? 0 : this.idle + 1;
      this.calm = !this.queue.length && this.bodies.every(b => v(b) < .4) ? this.calm + 1 : 0;   // 碗边上还在挤着抖：抖了 1.5 秒也算停
      if (this.idle > 40 || this.calm > 90) { this.on = false; this.bodies.forEach(b => { b.px = b.x; b.py = b.y; }); return; }
      requestAnimationFrame(() => this.tick());
    },
    settle(n) { for (let i = 0; i < n; i++) this.step(); this.bodies.forEach(b => { b.px = b.x; b.py = b.y; this.draw(b); }); },

    step() {
      if (this.queue.length && this.k++ % 16 === 0) { const [key, el, where] = this.queue.shift(); this.add(key, el, ...where()); }
      const heap = this.bodies;
      for (const b of heap) {
        const vx = Math.max(-12, Math.min(12, (b.x - b.px) * .99)), vy = Math.max(-14, Math.min(14, (b.y - b.py) * .99));   // 限速：挤得猛也不会飞出去
        b.px = b.x; b.py = b.y; b.x += vx; b.y += vy + .32;                                                                 // 重力
      }
      for (let it = 0; it < 5; it++) {
        for (let i = 0; i < heap.length; i++) for (let j = i + 1; j < heap.length; j++) {
          const p = heap[i], q = heap[j], dx = q.x - p.x, dy = q.y - p.y, d2 = dx * dx + dy * dy, min = 2 * R - 2;
          if (d2 >= min * min || d2 < 1e-6) continue;
          const d = Math.sqrt(d2), push = (min - d) / 2, nx = dx / d, ny = dy / d;
          p.x -= nx * push; p.y -= ny * push; q.x += nx * push; q.y += ny * push;
          const top = ny > 0 ? p : q;                     // 压在别人上面的：横着滑得慢（摩擦），才堆得起来
          if (Math.abs(ny) > .3) top.x = top.px + (top.x - top.px) * .55;
        }
        for (const b of heap) {
          b.x = Math.max(R, Math.min(this.W - R, b.x));
          const pen = b.y + R - this.floor(b.x);
          if (pen > 0) {                                  // 碰到碗底：沿碗面的法线推回去，所以在斜坡上会往中间滑
            const s = this.side(b.x) ? this.SLOPE * Math.sign(b.x - this.W / 2) : 0, k = 1 / Math.sqrt(1 + s * s), d = pen * k;
            b.x -= s * k * d; b.y -= k * d;
            b.x = b.px + (b.x - b.px) * .92;
          }
        }
      }
      for (const b of heap) {                             // 滚的时候跟着转一点，慢下来回到各自歪着的角度
        const vx = b.x - b.px;
        if (!this.side(b.x) && Math.hypot(vx, b.y - b.py) < .12) { b.px = b.x; b.py = b.y; }   // 静摩擦：慢到这样就停住，堆不会一直往外塌
        b.a = Math.max(-.6, Math.min(.6, b.a + vx / R * .5));
        if (Math.abs(vx) < .2) b.a += (b.rest - b.a) * .03;
      }
    },
    draw(b) { b.el.style.transform = `translate(${(b.x - R).toFixed(1)}px,${(b.y - R).toFixed(1)}px) rotate(${b.a.toFixed(3)}rad)`; },
  };
  return P;
})();
