import 'package:supabase_flutter/supabase_flutter.dart';

/// Headers for every FastAPI backend call: JSON plus the user's login token.
///
/// Refreshes the token first when it has expired, e.g. after the phone slept.
Future<Map<String, String>> backendHeaders(SupabaseClient client) async {
  var session = client.auth.currentSession;
  if (session != null && session.isExpired) {
    session = (await client.auth.refreshSession()).session;
  }

  return {
    'Content-Type': 'application/json',
    if (session != null) 'Authorization': 'Bearer ${session.accessToken}',
  };
}
