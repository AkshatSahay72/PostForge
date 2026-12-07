import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, PostItem } from "../api";

export function DashboardPage() {
  const [posts, setPosts] = useState<PostItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        setPosts(await api.listPosts());
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load posts");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  return (
    <div className="page-container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
        <h2 style={{ margin: 0 }}>Recent Posts</h2>
        <Link to="/new" className="btn btn-primary">
          + New Post
        </Link>
      </div>

      {error && <div className="error-box">{error}</div>}
      {loading && <p>Loading posts...</p>}

      {!loading && posts.length === 0 && (
        <div className="card">
          <p style={{ marginTop: 0 }}>No posts yet. Upload a real product photo and create your first post.</p>
          <Link to="/new" className="btn btn-primary">
            Create First Post
          </Link>
        </div>
      )}

      <div className="grid-2">
        {posts.map((post) => (
          <Link key={post.id} to={`/posts/${post.id}`} className="card" style={{ display: "block" }}>
            {post.preview_url && (
              <img src={post.preview_url} alt={post.description} className="preview-img" style={{ marginBottom: "0.75rem" }} />
            )}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
              <strong style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {post.description}
              </strong>
              <span className={`badge ${post.status === "approved" ? "badge-approved" : ""}`}>
                {post.status}
              </span>
            </div>
            <div style={{ fontSize: "0.8rem", color: "var(--muted)", marginTop: "0.25rem" }}>
              v{post.current_version} • {post.revision_count}/5 AI revisions
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
