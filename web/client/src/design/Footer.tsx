import { useHrefWith } from "../session/url";
import "./Footer.css";

/** The slim footer in every window (web/CLAUDE.md 5.2): the Photo credits page, and what is
 * synthetic. Around Boston rooms are real posts shown as room facts, so they are named apart
 * (R-DATA-02, R-AGG-01; S3 decision). */
export function Footer() {
  const credits = useHrefWith({ page: "credits" });
  return (
    <footer className="footer">
      <p className="footer__text">
        All Roomr users and listings are synthetic. Around Boston shows real room facts from public posts, unverified.
      </p>
      <a className="footer__link" href={credits}>
        Photo credits
      </a>
    </footer>
  );
}
