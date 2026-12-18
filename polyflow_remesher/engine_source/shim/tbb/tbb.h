// Minimal stand-in for the few TBB features used by Instant Meshes (std::thread based).
#pragma once
#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <functional>
#include <mutex>
#include <queue>
#include <thread>
#include <vector>
namespace tbb {
template <class T> class blocked_range {
public:
    blocked_range(T b, T e, size_t g = 1) : b_(b), e_(e), g_(g ? g : 1) {}
    T begin() const { return b_; } T end() const { return e_; }
    size_t size() const { return e_ > b_ ? size_t(e_ - b_) : 0; }
    size_t grainsize() const { return g_; } bool empty() const { return !(b_ < e_); }
private: T b_, e_; size_t g_;
};
class pool {
public:
    static pool &get() { static pool p; return p; }
    static int &wanted() { static int n = 0; return n; }
    // Calls f(0..n-1). Runs serially when nested or when another thread owns the pool.
    void run(size_t n, const std::function<void(size_t)> &f) {
        std::unique_lock<std::mutex> own(owner_, std::defer_lock);
        if (n < 2 || inside() || workers_.empty() || !own.try_lock()) {
            for (size_t i = 0; i < n; ++i) f(i);
            return;
        }
        { std::lock_guard<std::mutex> l(m_);
          f_ = &f; n_ = n; next_ = 0; busy_ = workers_.size(); ++epoch_; }
        wake_.notify_all();
        work();
        std::unique_lock<std::mutex> l(m_);
        done_.wait(l, [&] { return busy_ == 0; });
    }
    size_t threads() const { return workers_.size() + 1; }
private:
    pool() {
        int n = wanted() > 0 ? wanted() : (int) std::thread::hardware_concurrency();
        for (int i = 1; i < n; ++i) workers_.emplace_back([this] {
            uint64_t seen = 0;
            for (;;) {
                { std::unique_lock<std::mutex> l(m_);
                  wake_.wait(l, [&] { return stop_ || epoch_ != seen; });
                  if (stop_) return; seen = epoch_; }
                work();
                { std::lock_guard<std::mutex> l(m_); if (--busy_ == 0) done_.notify_one(); }
            }
        });
    }
    ~pool() { { std::lock_guard<std::mutex> l(m_); stop_ = true; } wake_.notify_all();
              for (auto &t : workers_) t.join(); }
    static bool &inside() { static thread_local bool v = false; return v; }
    void work() { inside() = true; for (size_t i; (i = next_++) < n_;) (*f_)(i); inside() = false; }
    std::vector<std::thread> workers_; std::mutex owner_, m_; std::condition_variable wake_, done_;
    const std::function<void(size_t)> *f_ = nullptr; std::atomic<size_t> next_{0};
    size_t n_ = 0, busy_ = 0; uint64_t epoch_ = 0; bool stop_ = false;
};
template <class R> size_t chunk_size(const R &r) {
    return std::max(r.grainsize(), r.size() / (pool::get().threads() * 8) + 1);
}
template <class T, class F> void parallel_for(const blocked_range<T> &r, const F &f) {
    if (r.empty()) return;
    size_t c = chunk_size(r), n = (r.size() + c - 1) / c;
    pool::get().run(n, [&](size_t i) {
        f(blocked_range<T>(T(r.begin() + i * c), T(r.begin() + std::min(r.size(), (i + 1) * c)), r.grainsize()));
    });
}
template <class T, class F> void parallel_for(T b, T e, const F &f) {
    parallel_for(blocked_range<T>(b, e, 256), [&](const blocked_range<T> &r) { for (T i = r.begin(); i < r.end(); ++i) f(i); });
}
template <class T, class V, class F, class J> V reduce_(const blocked_range<T> &r, const V &id, const F &f, const J &j, size_t c) {
    if (r.empty()) return id;
    size_t n = (r.size() + c - 1) / c;
    std::vector<V> part(n, id);
    pool::get().run(n, [&](size_t i) {
        part[i] = f(blocked_range<T>(T(r.begin() + i * c), T(r.begin() + std::min(r.size(), (i + 1) * c)), r.grainsize()), id);
    });
    V out = part[0];
    for (size_t i = 1; i < n; ++i) out = j(out, part[i]);
    return out;
}
template <class T, class V, class F, class J> V parallel_reduce(const blocked_range<T> &r, const V &id, const F &f, const J &j) { return reduce_(r, id, f, j, chunk_size(r)); }
// Fixed chunks, so the result does not depend on the number of threads.
template <class T, class V, class F, class J> V parallel_deterministic_reduce(const blocked_range<T> &r, const V &id, const F &f, const J &j) { return reduce_(r, id, f, j, std::max<size_t>(r.grainsize(), 1024)); }
template <class I, class C> void parallel_sort(I b, I e, const C &c) { std::sort(b, e, c); }
template <class I> void parallel_sort(I b, I e) { std::sort(b, e); }
class spin_mutex {
public:
    void lock() { while (f_.exchange(true, std::memory_order_acquire)) std::this_thread::yield(); }
    void unlock() { f_.store(false, std::memory_order_release); }
    spin_mutex() {} spin_mutex(const spin_mutex &) {}
    class scoped_lock { public: explicit scoped_lock(spin_mutex &m) : m_(m) { m_.lock(); }
        ~scoped_lock() { m_.unlock(); } private: spin_mutex &m_; };
private: std::atomic<bool> f_{false};
};
template <class T> class concurrent_vector : public std::vector<T> {
public: void push_back(const T &v) { std::lock_guard<std::mutex> l(m_); std::vector<T>::push_back(v); }
private: std::mutex m_;
};
template <class T, class C> class concurrent_priority_queue {
public: void push(const T &v) { std::lock_guard<std::mutex> l(m_); q_.push(v); }
    bool try_pop(T &v) { std::lock_guard<std::mutex> l(m_); if (q_.empty()) return false; v = q_.top(); q_.pop(); return true; }
    bool empty() const { return q_.empty(); }
private: std::priority_queue<T, std::vector<T>, C> q_; std::mutex m_;
};
struct task_scheduler_init { enum { automatic = -1 }; explicit task_scheduler_init(int = -1) {} };
}
