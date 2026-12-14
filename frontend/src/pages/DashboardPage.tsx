import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Plus, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { api, PostItem, ShopActivity } from "../api";

export function DashboardPage() {
  const queryClient = useQueryClient();
  const {
    data: posts = [],
    isLoading: loading,
    error,
  } = useQuery<PostItem[]>({
    queryKey: ["posts"],
    queryFn: api.listPosts,
  });

  const { data: activity } = useQuery<ShopActivity>({
    queryKey: ["activity"],
    queryFn: api.getActivity,
  });

  const prefetchPost = (postId: string) => {
    void queryClient.prefetchQuery({
      queryKey: ["post", postId],
      queryFn: () => api.getPost(postId),
      staleTime: 60_000,
    });
  };

  return (
    <div className="page-container">
      <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap", background: "var(--primary-soft)", borderColor: "var(--primary)" }}>
        <div style={{ flex: 1, minWidth: 200 }}>
          <div style={{ fontWeight: 700, fontSize: "1rem", color: "var(--text)" }}>
            {activity?.posted_today ? "Today's moment shared!" : "Today's Moment"}
          </div>
          <div style={{ fontSize: "0.86rem", color: "var(--text-muted)", marginTop: "0.2rem" }}>
            {activity
              ? `${activity.posts_this_week} post${activity.posts_this_week === 1 ? "" : "s"} this week • ${activity.posted_today ? "Great consistency!" : "Share a quick real photo in 30 seconds"}`
              : "Share a quick real photo from your shop in 30 seconds"}
          </div>
        </div>
        <Link to="/new?intent=moment&style_level=plain" className="btn btn-primary">
          <Camera size={18} aria-hidden="true" />
          <span>{activity?.posted_today ? "Share Another Moment" : "Share Today's Moment"}</span>
        </Link>
      </div>

      <div className="page-header">
        <h1 className="page-title">Recent Posts</h1>
        <Link to="/new" className="btn btn-primary">
          <Plus size={18} aria-hidden="true" />
          <span>Create post</span>
        </Link>
      </div>

      {error && <div className="error-box">{error instanceof Error ? error.message : "Failed to load posts"}</div>}
      {loading && (
        <div className="posts-grid" aria-busy="true">
          {[1, 2, 3].map((n) => (
            <div key={n} className="card skeleton-card" style={{ height: 260 }} />
          ))}
        </div>
      )}

      {!loading && posts.length === 0 && (
        <div className="card empty-state">
          <Sparkles size={32} style={{ color: "var(--primary)", marginBottom: "0.5rem" }} aria-hidden="true" />
          <h2 style={{ margin: "0 0 0.35rem", fontSize: "1.15rem" }}>Create your first branded post</h2>
          <p style={{ margin: "0 0 1rem", color: "var(--text-muted)" }}>
            Upload a real product photo and get 3 ready-to-share designs in seconds.
          </p>
          <Link to="/new" className="btn btn-primary">
            <Plus size={18} aria-hidden="true" />
            <span>Create post</span>
          </Link>
        </div>
      )}

      {!loading && posts.length > 0 && (
        <div className="posts-grid">
          {posts.map((post) => {
            const thumb = post.thumb_url || post.preview_url;
            return (
              <Link
                key={post.id}
                to={`/posts/${post.id}`}
                className="card post-card"
                onMouseEnter={() => prefetchPost(post.id)}
                onTouchStart={() => prefetchPost(post.id)}
              >
                {thumb && (
                  <div className="preview-frame post-card-thumb">
                    <img
                      src={thumb}
                      alt={post.description}
                      width={320}
                      height={320}
                      loading="lazy"
                      className="post-thumb-img"
                    />
                  </div>
                )}
                <div className="post-card-meta">
                  <strong className="post-card-title">{post.description}</strong>
                  <span className={`badge ${post.status === "approved" ? "badge-approved" : ""}`}>
                    {post.status}
                  </span>
                </div>
                <div style={{ fontSize: "0.8rem", color: "var(--text-muted)", marginTop: "0.25rem" }}>
                  v{post.current_version} • {post.revision_count}/5 AI fixes
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
