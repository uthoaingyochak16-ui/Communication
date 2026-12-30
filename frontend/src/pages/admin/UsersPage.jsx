import UserDirectoryPage from "./UserDirectoryPage.jsx";

/** Users Profile is now just the people list (profile cards). Account creation, password
 *  reset, deactivate and delete live in the card's "⋯" menu / the "নতুন অ্যাকাউন্ট" button. */
export default function UsersPage({ currentUser }) {
  return <UserDirectoryPage currentUser={currentUser} />;
}
