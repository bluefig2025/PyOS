// Raw lwIP callbacks. All API calls and device polling run on the supervisor
// thread, outside IRQs. User programs only get per-process descriptors.
#include <sys/random.h>
#include "lwip/init.h"
#include "lwip/dhcp.h"
#include "lwip/dns.h"
#include "lwip/tcp.h"
#include "lwip/udp.h"
#include "lwip/timeouts.h"
#include "lwip/etharp.h"
#include "netif/ethernet.h"
#include "lwip/ethip6.h"
uint32_t sys_now(void) { return timer_ticks * 10; }
uint32_t net_rand(void) {
  uint32_t value;
  if (getrandom(&value, sizeof(value), 0) != sizeof(value))
    return 0;
  return value;
}
static struct netif nic;
static int online;
static struct {
  unsigned len;
  byte data[1536];
} frames[64];
static unsigned front, back;
static err_t transmit(struct netif *n, struct pbuf *p) {
  if (p->tot_len > 1536 || back - front >= 64)
    return ERR_MEM;
  unsigned i = back++ % 64;
  frames[i].len = pbuf_copy_partial(p, frames[i].data, p->tot_len, 0);
  return ERR_OK;
}
static err_t setup_net(struct netif *n) {
  n->name[0] = 'p';
  n->name[1] = 'y';
  n->output = etharp_output;
  n->output_ip6 = ethip6_output;
  n->linkoutput = transmit;
  n->hwaddr_len = 6;
  n->mtu = 1500;
  n->flags = NETIF_FLAG_BROADCAST | NETIF_FLAG_ETHARP | NETIF_FLAG_MLD6 |
             NETIF_FLAG_LINK_UP;
  return ERR_OK;
}
struct endpoint {
  struct tcp_pcb *tcp;
  struct udp_pcb *udp;
  int used, connected, error, eof;
  unsigned len;
  byte data[49152];
};
static struct endpoint ends[20];
static void tcp_failed(void *arg, err_t err) {
  struct endpoint *s = arg;
  s->tcp = NULL;
  s->error = err == ERR_RST ? 104 : 110;
}
static err_t tcp_ready(void *arg, struct tcp_pcb *pcb, err_t err) {
  ((struct endpoint *)arg)->connected = 1;
  return ERR_OK;
}
static err_t received(void *arg, struct tcp_pcb *pcb, struct pbuf *p,
                      err_t err) {
  struct endpoint *s = arg;
  if (!p) {
    s->eof = 1;
    return ERR_OK;
  }
  if (p->tot_len > sizeof s->data - s->len)
    return ERR_MEM;
  s->len += pbuf_copy_partial(p, s->data + s->len, p->tot_len, 0);
  pbuf_free(p);
  return ERR_OK;
}
static void datagram(void *arg, struct udp_pcb *pcb, struct pbuf *p,
                     const ip_addr_t *ip, u16_t port) {
  struct endpoint *s = arg;
  if (p->tot_len + 2 <= sizeof s->data - s->len) {
    memcpy(s->data + s->len, &p->tot_len, 2);
    s->len += 2;
    s->len += pbuf_copy_partial(p, s->data + s->len, p->tot_len, 0);
  }
  pbuf_free(p);
}
static void drop_socket(struct endpoint *s) {
  if (s->tcp) {
    tcp_arg(s->tcp, NULL);
    tcp_recv(s->tcp, NULL);
    tcp_err(s->tcp, NULL);
    if (!s->connected || tcp_close(s->tcp) != ERR_OK)
      tcp_abort(s->tcp);
  }
  if (s->udp)
    udp_remove(s->udp);
  memset(s, 0, sizeof(*s));
}
static Obj net(size_t n, Obj const *a) {
  long op = number(a[0]);
  if (op == 0 && (n == 2 || n == 3)) {
    int dynamic = n == 3 && number(a[2]);
    if (online)
      os_error(16);
    Span m;
    span(a[1], &m, 0);
    if (m.len != 6)
      invalid("network MAC");
    ip4_addr_t ip, gw, mask;
    IP4_ADDR(&ip, 10, 0, 2, 15);
    IP4_ADDR(&gw, 10, 0, 2, 2);
    IP4_ADDR(&mask, 255, 255, 255, 0);
    if (dynamic)
      ip.addr = gw.addr = mask.addr = 0;
    lwip_init();
    if (!netif_add(&nic, &ip, &mask, &gw, NULL, setup_net, ethernet_input))
      os_error(5);
    memcpy(nic.hwaddr, m.buf, 6);
    netif_create_ip6_linklocal_address(&nic, 1);
    netif_ip6_addr_set_state(&nic, 0, IP6_ADDR_PREFERRED);
    if (!dynamic) {
      ip6_addr_t v6 = {0};
      IP6_ADDR(&v6, PP_HTONL(0xfec00000), 0, 0, PP_HTONL(0x15));
      netif_ip6_addr_set(&nic, 1, &v6);
      netif_ip6_addr_set_state(&nic, 1, IP6_ADDR_PREFERRED);
    } else {
      nic.ip6_autoconfig_enabled = 1;
    }
    netif_set_default(&nic);
    netif_set_up(&nic);
    if (dynamic && dhcp_start(&nic) != ERR_OK) {
      netif_remove(&nic);
      os_error(5);
    }
    online = 1;
    return Py_None;
  }
  if (!online)
    os_error(100);
  if (op == 11 && n == 1) {
    uint32_t config[] = {netif_ip4_addr(&nic)->addr, netif_ip4_netmask(&nic)->addr,
                         netif_ip4_gw(&nic)->addr, ip_2_ip4(dns_getserver(0))->addr};
    return bytestring((byte *)config, sizeof config);
  }
  if (op == 12 && n == 1)
    return bytestring((const byte *)netif_ip6_addr(&nic, 1)->addr, 16);
  if (op == 1 && n == 2) {
    Span data;
    span(a[1], &data, 0);
    if (data.len < 14 || data.len > 1518)
      invalid("ethernet length");
    struct pbuf *p = pbuf_alloc(PBUF_RAW, data.len, PBUF_RAM);
    if (p) {
      pbuf_take(p, data.buf, data.len);
      if (nic.input(p, &nic) != ERR_OK)
        pbuf_free(p);
    }
    return Py_None;
  }
  if (op == 2) {
    sys_check_timeouts();
    netif_poll(&nic);
    if (back == front)
      return Py_None;
    unsigned i = front++ % 64;
    return bytestring(frames[i].data, frames[i].len);
  }
  if (n < 2)
    invalid("socket");
  long id = number(a[1]);
  if (op == 3) {
    for (int i = 0; i < COUNT(ends); i++) {
      struct endpoint *s = &ends[i];
      if (s->used)
        continue;
      int type =
          (n > 2 && number(a[2]) == 10) ? IPADDR_TYPE_V6 : IPADDR_TYPE_V4;
      if (id == 1) {
        s->tcp = tcp_new_ip_type(type);
        if (!s->tcp)
          os_error(105);
        tcp_arg(s->tcp, s);
        tcp_err(s->tcp, tcp_failed);
        tcp_recv(s->tcp, received);
      } else {
        s->udp = udp_new_ip_type(type);
        if (!s->udp)
          os_error(105);
        udp_recv(s->udp, datagram, s);
      }
      s->used = 1;
      return integer(i);
    }
    os_error(24);
  }
  if (id < 0 || id >= COUNT(ends) || !ends[id].used)
    os_error(9);
  struct endpoint *s = &ends[id];
  if (op == 4) {
    drop_socket(s);
    return Py_None;
  }
  if (op == 5) {
    int writable =
        s->connected && (s->udp || (s->tcp && tcp_sndbuf(s->tcp) > 0));
    return integer((s->len || s->eof ? 1 : 0) | (writable ? 4 : 0) |
                   (s->error ? 8 : 0));
  }
  if (op == 6)
    return integer(s->error);
  if (s->error)
    os_error(s->error);
  if (op == 7 && n == 3) {
    Span v;
    span(a[2], &v, 0);
    if (v.len < 8)
      invalid("address");
    byte *b = v.buf;
    ip_addr_t addr = {0};
    if (b[0] == 10 && v.len >= 28) {
      IP_SET_TYPE_VAL(addr, IPADDR_TYPE_V6);
      memcpy(ip_2_ip6(&addr)->addr, b + 8, 16);
    } else if (b[0] == 2) {
      IP_SET_TYPE_VAL(addr, IPADDR_TYPE_V4);
      memcpy(&ip_2_ip4(&addr)->addr, b + 4, 4);
    } else
      os_error(97);
    unsigned port = b[2] * 256 + b[3];
    if (s->udp) {
      if (udp_connect(s->udp, &addr, port) != ERR_OK)
        os_error(101);
      s->connected = 1;
    } else if (tcp_connect(s->tcp, &addr, port, tcp_ready) != ERR_OK)
      os_error(101);
    return integer(0);
  }
  if (op == 8 && n == 3) {
    Span data;
    span(a[2], &data, 0);
    size_t len = data.len;
    if (s->udp) {
      if (len > 1472)
        os_error(90);
      struct pbuf *p = pbuf_alloc(PBUF_TRANSPORT, len, PBUF_RAM);
      if (!p)
        os_error(105);
      pbuf_take(p, data.buf, len);
      err_t r = udp_send(s->udp, p);
      pbuf_free(p);
      if (r != ERR_OK)
        os_error(101);
    } else {
      if (!s->connected)
        os_error(107);
      if (len > tcp_sndbuf(s->tcp))
        len = tcp_sndbuf(s->tcp);
      if (!len ||
          tcp_write(s->tcp, data.buf, len, TCP_WRITE_FLAG_COPY) != ERR_OK)
        os_error(11);
      tcp_output(s->tcp);
    }
    return integer(len);
  }
  if (op == 9 && n == 4) {
    unsigned len = number(a[2]), peek = number(a[3]), off = 0, total = s->len;
    if (!total && !s->eof)
      os_error(11);
    if (s->udp) {
      off = 2;
      total = s->data[0] + 256 * s->data[1];
    }
    if (len > total)
      len = total;
    Obj result = bytestring(s->data + off, len);
    if (!peek) {
      unsigned consumed = s->udp ? total + 2 : len;
      s->len -= consumed;
      memmove(s->data, s->data + consumed, s->len);
      if (s->tcp)
        tcp_recved(s->tcp, len);
    }
    return result;
  }
  if (op == 10)
    return integer(s->udp ? s->udp->local_port : s->tcp->local_port);
  invalid("network operation");
}
METHOD(net, 1, 4)
