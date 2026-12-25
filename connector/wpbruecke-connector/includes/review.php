<?php
/**
 * The review screen: wp-admin/admin.php?page=wpbruecke-review(&post=<id>).
 *
 * Shows a post (or a draft copy beside the live post it changes) AND the site change set
 * staged by Hermes. Every button is a POST to admin-post.php with a nonce and acts with the
 * logged-in person's own capabilities per line; nothing changes on GET. Hermes only links here.
 *
 * Cross-lane seam 1 (M-G2 / R19): when applying a staged page copy, also copies `_generate-*`
 * post meta from the staged copy onto the live post.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Register the hidden admin page (no menu entry; the desk and the row links open it).
 */
function wpbruecke_review_menu() {
	add_submenu_page(
		'',
		__( 'WPBrücke review', 'wpbruecke-connector' ),
		__( 'WPBrücke review', 'wpbruecke-connector' ),
		'edit_posts',
		'wpbruecke-review',
		'wpbruecke_review_render'
	);
}
add_action( 'admin_menu', 'wpbruecke_review_menu' );

/**
 * A "Review" row link on drafts and draft copies in the post and page lists.
 *
 * @param string[] $actions Row actions.
 * @param WP_Post  $post    Post.
 * @return string[]
 */
function wpbruecke_review_row_action( $actions, $post ) {
	$is_copy = (int) get_post_meta( $post->ID, '_wpbruecke_source', true ) > 0;
	if ( ( $is_copy || in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) && current_user_can( 'edit_post', $post->ID ) ) {
		$actions['wpbruecke_review'] = '<a href="' . esc_url( wpbruecke_review_url( $post->ID ) ) . '">' . esc_html__( 'Review', 'wpbruecke-connector' ) . '</a>';
	}
	return $actions;
}
add_filter( 'post_row_actions', 'wpbruecke_review_row_action', 10, 2 );
add_filter( 'page_row_actions', 'wpbruecke_review_row_action', 10, 2 );

/**
 * The verbs of the review screen.
 *
 * @return string[]
 */
function wpbruecke_review_verbs() {
	return array( 'publish', 'schedule', 'apply', 'brand', 'legal_confirm' );
}

/**
 * Nonce action for one verb and post.
 *
 * @param string $verb    Verb.
 * @param int    $post_id Post ID (0 for brand).
 * @return string
 */
function wpbruecke_review_nonce_action( $verb, $post_id ) {
	return 'wpbruecke_review_' . $verb . '_' . (int) $post_id;
}

/**
 * Nonce action for a change-set action (apply, undo, discard).
 *
 * @param string $verb Verb.
 * @return string
 */
function wpbruecke_changeset_nonce_action( $verb ) {
	return 'wpbruecke_changeset_' . $verb;
}

/**
 * Notices the screen shows after a redirect (code => [type, text]).
 *
 * @return array<string,array>
 */
function wpbruecke_review_notices() {
	return array(
		'published'      => array( 'success', __( 'Published.', 'wpbruecke-connector' ) ),
		'scheduled'      => array( 'success', __( 'Scheduled.', 'wpbruecke-connector' ) ),
		'applied'        => array( 'success', __( 'The copy was applied to the live post (a revision keeps the old version) and the copy moved to the trash.', 'wpbruecke-connector' ) ),
		'brand_applied'  => array( 'success', __( 'The staged colours are now GeneratePress\' global colours.', 'wpbruecke-connector' ) ),
		'cs_applied'     => array( 'success', __( 'Selected site changes were applied.', 'wpbruecke-connector' ) ),
		'cs_partial'     => array( 'warning', __( 'Some site changes were applied; others were skipped (conflict, missing capability, or error).', 'wpbruecke-connector' ) ),
		'cs_undone'      => array( 'success', __( 'The last apply was undone.', 'wpbruecke-connector' ) ),
		'cs_undone_part' => array( 'warning', __( 'The last apply was partially undone; lines edited by hand since Apply were left as they are.', 'wpbruecke-connector' ) ),
		'cs_discarded'   => array( 'success', __( 'Staged changes were discarded.', 'wpbruecke-connector' ) ),
		'cs_dep_missing' => array( 'error', __( 'Selected changes depend on unselected staged lines. Select the dependencies too or use Apply all.', 'wpbruecke-connector' ) ),
		'cs_nothing'     => array( 'error', __( 'There are no staged changes to apply.', 'wpbruecke-connector' ) ),
		'cs_no_undo'     => array( 'error', __( 'There is no applied change set to undo.', 'wpbruecke-connector' ) ),
		'denied'         => array( 'error', __( 'Your WordPress user is not allowed to do this.', 'wpbruecke-connector' ) ),
		'bad_date'       => array( 'error', __( 'Pick a date and time in the future.', 'wpbruecke-connector' ) ),
		'not_draft'      => array( 'error', __( 'This post is already published.', 'wpbruecke-connector' ) ),
		'no_source'      => array( 'error', __( 'The live post of this copy no longer exists.', 'wpbruecke-connector' ) ),
		'not_gp'         => array( 'error', __( 'The active theme is not GeneratePress, so the staged brand was not applied.', 'wpbruecke-connector' ) ),
		'nothing_staged' => array( 'error', __( 'There is no staged brand.', 'wpbruecke-connector' ) ),
		'failed'         => array( 'error', __( 'WordPress refused the change.', 'wpbruecke-connector' ) ),
		'live_changed'    => array( 'error', __( 'The live page changed since this copy was staged, so the copy was not applied. Stage the change again so nobody\'s edit is lost.', 'wpbruecke-connector' ) ),
		'kses_stripped'   => array( 'error', __( 'WordPress would strip HTML from this page for your user, so the copy was not applied. A user who may post unfiltered HTML applies it.', 'wpbruecke-connector' ) ),
		'legal_skeleton'  => array( 'error', __( 'This page is still a legal skeleton marked "needs your legal text". Paste your legal text and click "My legal text is in" before publishing.', 'wpbruecke-connector' ) ),
		'legal_confirmed' => array( 'success', __( 'Legal skeleton marker removed. You can now review and publish this page.', 'wpbruecke-connector' ) ),
	);
}

/**
 * Store a short user-scoped detail notice for the next render (60 s TTL).
 *
 * @param string $detail Plain detail text.
 */
function wpbruecke_review_set_detail( $detail ) {
	$uid = get_current_user_id();
	if ( $uid > 0 && '' !== trim( (string) $detail ) ) {
		set_transient( 'wpbruecke_review_detail_' . $uid, (string) $detail, 60 );
	}
}

/**
 * Consume the user-scoped detail notice if any.
 *
 * @return string
 */
function wpbruecke_review_pop_detail() {
	$uid = get_current_user_id();
	if ( $uid <= 0 ) {
		return '';
	}
	$key = 'wpbruecke_review_detail_' . $uid;
	$val = get_transient( $key );
	if ( false !== $val ) {
		delete_transient( $key );
		return (string) $val;
	}
	return '';
}

/**
 * Redirect back to the screen with a notice code, then stop.
 *
 * @param int    $post_id Post ID.
 * @param string $code    Notice code.
 */
function wpbruecke_review_redirect( $post_id, $code ) {
	wp_safe_redirect( add_query_arg( 'wpb_notice', $code, wpbruecke_review_url( $post_id ) ) );
	exit;
}

/**
 * Post type label for display.
 *
 * @param WP_Post $post Post.
 * @return string
 */
function wpbruecke_review_type_label( $post ) {
	$type = get_post_type_object( $post->post_type );
	return $type ? $type->labels->singular_name : $post->post_type;
}

/**
 * Whether the current user may publish posts of this post's type.
 *
 * @param WP_Post $post Post.
 * @return bool
 */
function wpbruecke_review_can_publish( $post ) {
	$type = get_post_type_object( $post->post_type );
	return $type && current_user_can( $type->cap->publish_posts ) && current_user_can( 'edit_post', $post->ID );
}

/**
 * Open a form to admin-post.php for one verb.
 *
 * @param string $verb    Verb.
 * @param int    $post_id Post ID.
 */
function wpbruecke_review_form_open( $verb, $post_id ) {
	echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="display:inline-block;margin:0 12px 12px 0;">';
	echo '<input type="hidden" name="action" value="' . esc_attr( 'wpbruecke_review_' . $verb ) . '" />';
	echo '<input type="hidden" name="post" value="' . esc_attr( (string) (int) $post_id ) . '" />';
	wp_nonce_field( wpbruecke_review_nonce_action( $verb, $post_id ) );
}

/**
 * One post's summary rows.
 *
 * @param WP_Post $post Post.
 */
function wpbruecke_review_post_box( $post ) {
	$status = get_post_status_object( $post->post_status );
	echo '<table class="widefat striped" style="max-width:720px"><tbody>';
	echo '<tr><th scope="row">' . esc_html__( 'Title', 'wpbruecke-connector' ) . '</th><td>' . esc_html( get_the_title( $post ) ) . '</td></tr>';
	echo '<tr><th scope="row">' . esc_html__( 'Type', 'wpbruecke-connector' ) . '</th><td>' . esc_html( wpbruecke_review_type_label( $post ) ) . '</td></tr>';
	echo '<tr><th scope="row">' . esc_html__( 'Status', 'wpbruecke-connector' ) . '</th><td>' . esc_html( $status ? $status->label : $post->post_status ) . '</td></tr>';
	echo '<tr><th scope="row">' . esc_html__( 'Last saved', 'wpbruecke-connector' ) . '</th><td>' . esc_html( get_the_modified_date( '', $post ) . ' ' . get_the_modified_time( '', $post ) ) . '</td></tr>';
	echo '<tr><th scope="row">' . esc_html__( 'Open', 'wpbruecke-connector' ) . '</th><td>';
	if ( 'publish' === $post->post_status ) {
		echo '<a href="' . esc_url( get_permalink( $post ) ) . '" target="_blank" rel="noopener">' . esc_html__( 'View live', 'wpbruecke-connector' ) . '</a>';
	} else {
		$link = wpbruecke_preview_link( $post );
		if ( ! is_wp_error( $link ) ) {
			echo '<a href="' . esc_url( $link['url'] ) . '" target="_blank" rel="noopener">' . esc_html__( 'Preview', 'wpbruecke-connector' ) . '</a>';
		}
	}
	if ( current_user_can( 'edit_post', $post->ID ) ) {
		echo ' · <a href="' . esc_url( get_edit_post_link( $post->ID ) ) . '">' . esc_html__( 'Edit', 'wpbruecke-connector' ) . '</a>';
	}
	echo '</td></tr></tbody></table>';
}

/**
 * Format a before/after value safely for display on the review screen.
 *
 * @param mixed $val Value.
 * @return string
 */
function wpbruecke_review_format_value( $val ) {
	if ( null === $val || '' === $val ) {
		return '(empty)';
	}
	if ( is_bool( $val ) ) {
		return $val ? 'true' : 'false';
	}
	if ( is_scalar( $val ) ) {
		return (string) $val;
	}
	$encoded = wp_json_encode( $val );
	return is_string( $encoded ) ? $encoded : '(value)';
}

/**
 * Render the staged site change-set section (replaces 0.5.0 brand box).
 */
function wpbruecke_review_changeset_section() {
	if ( ! function_exists( 'wpbruecke_changeset_get' ) ) {
		return;
	}
	$cs        = wpbruecke_changeset_get();
	$ops       = isset( $cs['ops'] ) && is_array( $cs['ops'] ) ? $cs['ops'] : array();
	$snapshots = isset( $cs['snapshots'] ) && is_array( $cs['snapshots'] ) ? $cs['snapshots'] : array();

	$active_ops = array();
	foreach ( $ops as $op ) {
		if ( in_array( $op['state'], array( 'staged', 'conflict', 'failed' ), true ) ) {
			$active_ops[] = $op;
		}
	}
	if ( empty( $active_ops ) && empty( $snapshots ) ) {
		return;
	}

	echo '<h2>' . esc_html__( 'Staged site changes', 'wpbruecke-connector' ) . '</h2>';

	if ( ! empty( $active_ops ) ) {
		$sorted = wpbruecke_changeset_sort_ops( $active_ops );
		if ( ! is_wp_error( $sorted ) ) {
			$active_ops = $sorted;
		}

		// Preview link for staged ops.
		if ( function_exists( 'wpbruecke_changeset_preview_link' ) && ! empty( $cs['set_hash'] ) ) {
			$plink = wpbruecke_changeset_preview_link();
			if ( ! is_wp_error( $plink ) && ! empty( $plink['url'] ) ) {
				echo '<p><a class="button" href="' . esc_url( $plink['url'] ) . '" target="_blank" rel="noopener">' . esc_html__( 'Preview staged site changes', 'wpbruecke-connector' ) . '</a></p>';
			}
		}

		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '">';
		echo '<input type="hidden" name="action" value="wpbruecke_changeset_apply" />';
		wp_nonce_field( wpbruecke_changeset_nonce_action( 'apply' ) );

		echo '<table class="widefat striped" style="max-width:1040px;margin-bottom:12px;">';
		echo '<thead><tr>';
		echo '<th style="width:28px"></th>';
		echo '<th>' . esc_html__( 'Change', 'wpbruecke-connector' ) . '</th>';
		echo '<th>' . esc_html__( 'Before', 'wpbruecke-connector' ) . '</th>';
		echo '<th>' . esc_html__( 'After', 'wpbruecke-connector' ) . '</th>';
		echo '<th>' . esc_html__( 'Notes', 'wpbruecke-connector' ) . '</th>';
		echo '</tr></thead><tbody>';

		$any_applicable = false;
		foreach ( $active_ops as $op ) {
			$needs        = isset( $op['needs'] ) && is_array( $op['needs'] ) ? $op['needs'] : array();
			$missing_caps = wpbruecke_changeset_missing_caps( $needs );
			$is_conflict  = ! empty( $op['live_changed'] ) || 'conflict' === $op['state'];
			$disabled     = ! empty( $missing_caps ) || $is_conflict;
			if ( ! $disabled && 'staged' === $op['state'] ) {
				$any_applicable = true;
			}
			$row_style = $disabled ? ' style="opacity:0.6;background:#f6f7f7;"' : '';
			echo '<tr data-op-id="' . esc_attr( $op['id'] ) . '"' . $row_style . '>';
			echo '<td><input type="checkbox" name="ops[]" value="' . esc_attr( $op['id'] ) . '"' . ( $disabled ? ' disabled="disabled"' : ' checked="checked"' ) . ' /></td>';
			echo '<td><strong>' . esc_html( $op['words'] ) . '</strong><br /><small>' . esc_html( $op['kind'] . ( '' !== $op['key'] ? '.' . $op['key'] : '' ) ) . '</small></td>';
			$ba     = isset( $op['before_after'] ) && is_array( $op['before_after'] ) ? $op['before_after'] : array();
			$before = isset( $ba['before'] ) ? wpbruecke_review_format_value( $ba['before'] ) : '';
			$after  = isset( $ba['after'] ) ? wpbruecke_review_format_value( $ba['after'] ) : '';
			$is_bank = ( 'wc_offline_payment' === $op['kind'] );
			echo '<td><code>' . esc_html( $before ) . '</code></td>';
			if ( $is_bank ) {
				echo '<td><div style="padding:6px;border:2px solid #d63638;background:#fff;">' . esc_html( $after ) . '</div></td>';
			} else {
				echo '<td><code>' . esc_html( $after ) . '</code></td>';
			}
			$notes = array();
			if ( $is_conflict ) {
				$notes[] = '<span style="color:#d63638;">' . esc_html__( 'changed on the site since Hermes staged this', 'wpbruecke-connector' ) . '</span>';
			}
			if ( ! empty( $missing_caps ) ) {
				$notes[] = '<span>' . esc_html( sprintf( 'Needs capability: %s', implode( ', ', $missing_caps ) ) ) . '</span>';
			}
			if ( isset( $op['undo'] ) && 'not_lossless' === $op['undo'] ) {
				$notes[] = '<span>' . esc_html__( 'Undo is not lossless', 'wpbruecke-connector' ) . '</span>';
			}
			$op_warning = ! empty( $op['warning'] ) ? (string) $op['warning'] : '';
			if ( 'gp_element' === $op['kind'] && ( ! defined( 'DISALLOW_FILE_EDIT' ) || ! DISALLOW_FILE_EDIT ) ) {
				if ( '' === $op_warning || false === strpos( $op_warning, 'DISALLOW_FILE_EDIT' ) ) {
					$dfe_msg    = __( "DISALLOW_FILE_EDIT is not set in wp-config.php. While GP Elements is active, any user with unfiltered_html who can edit a Hook element can run PHP. Add define( 'DISALLOW_FILE_EDIT', true ); to wp-config.php.", 'wpbruecke-connector' );
					$op_warning = '' !== $op_warning ? ( $op_warning . ' ' . $dfe_msg ) : $dfe_msg;
				}
			}
			if ( '' !== $op_warning ) {
				$notes[] = '<span class="wpb-op-warning" style="color:#996800;font-weight:600;">' . esc_html( $op_warning ) . '</span>';
			}
			if ( ! empty( $op['depends_on'] ) ) {
				$notes[] = '<span>' . esc_html( sprintf( 'Depends on: %s', implode( ', ', (array) $op['depends_on'] ) ) ) . '</span>';
			}
			if ( 'failed' === $op['state'] && ! empty( $op['error'] ) ) {
				$notes[] = '<span style="color:#d63638;">' . esc_html( (string) $op['error'] ) . '</span>';
			}
			echo '<td>' . implode( '<br />', $notes ) . '</td>';
			echo '</tr>';
		}
		echo '</tbody></table>';

		if ( $any_applicable ) {
			echo '<p>';
			echo '<button type="submit" name="mode" value="all" class="button button-primary" style="margin-right:8px;">' . esc_html__( 'Apply all', 'wpbruecke-connector' ) . '</button>';
			echo '<button type="submit" name="mode" value="selected" class="button" style="margin-right:8px;">' . esc_html__( 'Apply selected', 'wpbruecke-connector' ) . '</button>';
			echo '</p>';
		} else {
			echo '<p>' . esc_html__( 'No staged lines can be applied with your current user rights (or all lines have live conflicts).', 'wpbruecke-connector' ) . '</p>';
		}
		echo '</form>';

		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="display:inline-block;margin:0 12px 12px 0;">';
		echo '<input type="hidden" name="action" value="wpbruecke_changeset_discard" />';
		wp_nonce_field( wpbruecke_changeset_nonce_action( 'discard' ) );
		submit_button( __( 'Discard staged changes', 'wpbruecke-connector' ), 'secondary', 'submit', false );
		echo '</form>';
	}

	if ( ! empty( $snapshots ) ) {
		$last = $snapshots[ count( $snapshots ) - 1 ];
		echo '<h3>' . esc_html__( 'Applied change sets', 'wpbruecke-connector' ) . '</h3>';
		echo '<p>' . esc_html(
			sprintf(
				'Last apply (%s): %d operation(s). Earlier stacked applies: %d.',
				$last['at'],
				count( (array) $last['ops'] ),
				max( 0, count( $snapshots ) - 1 )
			)
		) . '</p>';
		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="display:inline-block;margin:0 12px 12px 0;">';
		echo '<input type="hidden" name="action" value="wpbruecke_changeset_undo" />';
		wp_nonce_field( wpbruecke_changeset_nonce_action( 'undo' ) );
		submit_button( __( 'Undo last apply', 'wpbruecke-connector' ), 'secondary', 'submit', false );
		echo '</form>';
	}
}

/**
 * GET: render the screen. Changes nothing.
 */
function wpbruecke_review_render() {
	if ( ! current_user_can( 'edit_posts' ) ) {
		wp_die( esc_html__( 'You are not allowed to review posts.', 'wpbruecke-connector' ), 403 );
	}
	// phpcs:disable WordPress.Security.NonceVerification.Recommended -- read-only screen.
	$post_id = isset( $_GET['post'] ) ? absint( wp_unslash( $_GET['post'] ) ) : 0;
	$notice  = isset( $_GET['wpb_notice'] ) ? sanitize_key( wp_unslash( $_GET['wpb_notice'] ) ) : '';
	// phpcs:enable
	echo '<div class="wrap">';
	echo '<h1>' . esc_html__( 'WPBrücke review', 'wpbruecke-connector' ) . '</h1>';
	$notices = wpbruecke_review_notices();
	$detail  = wpbruecke_review_pop_detail();
	if ( isset( $notices[ $notice ] ) ) {
		echo '<div class="notice notice-' . esc_attr( $notices[ $notice ][0] ) . '"><p>' . esc_html( $notices[ $notice ][1] );
		if ( '' !== $detail ) {
			echo ' ' . esc_html( $detail );
		}
		echo '</p></div>';
	}
	echo '<p>' . esc_html__( 'Every button here acts with your own WordPress user and its rights. Nothing changes until you click.', 'wpbruecke-connector' ) . '</p>';

	$post = $post_id ? get_post( $post_id ) : null;
	if ( $post_id && ( ! $post || ! current_user_can( 'edit_post', $post->ID ) ) ) {
		echo '<p>' . esc_html__( 'This post does not exist or you cannot edit it.', 'wpbruecke-connector' ) . '</p>';
		$post = null;
	}
	if ( $post ) {
		$source_id = (int) get_post_meta( $post->ID, '_wpbruecke_source', true );
		$source    = $source_id ? get_post( $source_id ) : null;
		if ( $source_id && 'trash' !== $post->post_status ) {
			echo '<div style="display:flex;gap:24px;flex-wrap:wrap">';
			echo '<div style="flex:1;min-width:320px"><h2>' . esc_html__( 'Draft copy', 'wpbruecke-connector' ) . '</h2>';
			wpbruecke_review_post_box( $post );
			echo '</div><div style="flex:1;min-width:320px"><h2>' . esc_html__( 'Live post it changes', 'wpbruecke-connector' ) . '</h2>';
			if ( $source && 'trash' !== $source->post_status ) {
				wpbruecke_review_post_box( $source );
			} else {
				echo '<p>' . esc_html__( 'The live post no longer exists.', 'wpbruecke-connector' ) . '</p>';
			}
			echo '</div></div>';
			if ( $source && 'trash' !== $source->post_status ) {
				if ( current_user_can( 'edit_post', $source->ID ) && current_user_can( 'delete_post', $post->ID ) ) {
					echo '<p>';
					wpbruecke_review_form_open( 'apply', $post->ID );
					submit_button( __( 'Apply copy to live post', 'wpbruecke-connector' ), 'primary', 'submit', false );
					echo '</form></p>';
				} else {
					echo '<p>' . esc_html__( 'Your user cannot edit the live post, so Apply is not offered.', 'wpbruecke-connector' ) . '</p>';
				}
			}
		} else {
			wpbruecke_review_post_box( $post );
			$is_legal_skeleton = function_exists( 'wpbruecke_is_legal_skeleton' ) && wpbruecke_is_legal_skeleton( $post->ID );
			if ( $is_legal_skeleton ) {
				echo '<div class="notice notice-error wpbruecke-legal-skeleton-warning" style="max-width:720px;margin:16px 0;">';
				echo '<p><strong>' . esc_html__( 'Blocking go-live warning: legal skeleton (needs your legal text).', 'wpbruecke-connector' ) . '</strong> ';
				echo esc_html__( 'This page carries noindex,nofollow and cannot be published until you paste your finished legal text and confirm below.', 'wpbruecke-connector' ) . '</p>';
				$can_confirm_legal = ( 'page' === $post->post_type ) ? current_user_can( 'edit_page', $post->ID ) : current_user_can( 'edit_post', $post->ID );
				if ( $can_confirm_legal ) {
					wpbruecke_review_form_open( 'legal_confirm', $post->ID );
					submit_button( __( 'My legal text is in', 'wpbruecke-connector' ), 'primary', 'submit', false );
					echo '</form>';
				}
				echo '</div>';
			} elseif ( in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) {
				if ( wpbruecke_review_can_publish( $post ) ) {
					echo '<div style="margin-top:16px">';
					wpbruecke_review_form_open( 'publish', $post->ID );
					submit_button( __( 'Publish now', 'wpbruecke-connector' ), 'primary', 'submit', false );
					echo '</form>';
					wpbruecke_review_form_open( 'schedule', $post->ID );
					echo '<input type="datetime-local" name="wpb_when" required /> ';
					submit_button( __( 'Schedule', 'wpbruecke-connector' ), 'secondary', 'submit', false );
					echo '</form></div>';
					echo '<p class="description">' . esc_html( sprintf( 'Schedule uses the site timezone (%s).', wp_timezone_string() ) ) . '</p>';
				} else {
					echo '<p>' . esc_html__( 'Your user cannot publish, so Publish and Schedule are not offered.', 'wpbruecke-connector' ) . '</p>';
				}
			}
		}
	} elseif ( ! $post_id ) {
		echo '<p>' . esc_html__( 'Open this screen from the WPBrücke review desk or from the Review link in the post list.', 'wpbruecke-connector' ) . '</p>';
	}
	wpbruecke_review_legal_skeletons_section( $post ? (int) $post->ID : 0 );
	wpbruecke_review_changeset_section();
	echo '</div>';
}

/**
 * Common start of every POST handler: nonce, then the post.
 *
 * @param string $verb Verb.
 * @return WP_Post|null Null for brand.
 */
function wpbruecke_review_begin( $verb ) {
	$post_id = isset( $_POST['post'] ) ? absint( wp_unslash( $_POST['post'] ) ) : 0; // phpcs:ignore WordPress.Security.NonceVerification.Missing -- checked on the next line.
	check_admin_referer( wpbruecke_review_nonce_action( $verb, $post_id ) );
	if ( 'brand' === $verb ) {
		return null;
	}
	$post = $post_id ? get_post( $post_id ) : null;
	if ( ! $post || ! current_user_can( 'edit_post', $post->ID ) ) {
		wpbruecke_review_redirect( $post_id, 'denied' );
	}
	return $post;
}

/**
 * POST publish: the person's own publish right.
 */
function wpbruecke_review_publish() {
	$post = wpbruecke_review_begin( 'publish' );
	if ( ! wpbruecke_review_can_publish( $post ) ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( ! in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) {
		wpbruecke_review_redirect( $post->ID, 'not_draft' );
	}
	if ( (int) get_post_meta( $post->ID, '_wpbruecke_source', true ) > 0 ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( function_exists( 'wpbruecke_is_legal_skeleton' ) && wpbruecke_is_legal_skeleton( $post->ID ) ) {
		wpbruecke_review_redirect( $post->ID, 'legal_skeleton' );
	}
	$result = wp_update_post(
		array(
			'ID'            => $post->ID,
			'post_status'   => 'publish',
			'post_date'     => current_time( 'mysql' ),
			'post_date_gmt' => current_time( 'mysql', true ),
			'edit_date'     => true,
		),
		true
	);
	wpbruecke_review_redirect( $post->ID, is_wp_error( $result ) || ! $result ? 'failed' : 'published' );
}
add_action( 'admin_post_wpbruecke_review_publish', 'wpbruecke_review_publish' );

/**
 * POST schedule: a future date in the site's time zone, the person's own publish right.
 */
function wpbruecke_review_schedule() {
	$post = wpbruecke_review_begin( 'schedule' );
	if ( ! wpbruecke_review_can_publish( $post ) ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( ! in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) {
		wpbruecke_review_redirect( $post->ID, 'not_draft' );
	}
	if ( (int) get_post_meta( $post->ID, '_wpbruecke_source', true ) > 0 ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( function_exists( 'wpbruecke_is_legal_skeleton' ) && wpbruecke_is_legal_skeleton( $post->ID ) ) {
		wpbruecke_review_redirect( $post->ID, 'legal_skeleton' );
	}
	$raw  = isset( $_POST['wpb_when'] ) ? sanitize_text_field( wp_unslash( $_POST['wpb_when'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Missing -- checked in wpbruecke_review_begin().
	$when = DateTimeImmutable::createFromFormat( 'Y-m-d\TH:i', $raw, wp_timezone() );
	if ( ! $when || $when->getTimestamp() <= time() + 60 ) {
		wpbruecke_review_redirect( $post->ID, 'bad_date' );
	}
	$local  = $when->format( 'Y-m-d H:i:s' );
	$result = wp_update_post(
		array(
			'ID'            => $post->ID,
			'post_status'   => 'future',
			'post_date'     => $local,
			'post_date_gmt' => get_gmt_from_date( $local ),
			'edit_date'     => true,
		),
		true
	);
	wpbruecke_review_redirect( $post->ID, is_wp_error( $result ) || ! $result ? 'failed' : 'scheduled' );
}
add_action( 'admin_post_wpbruecke_review_schedule', 'wpbruecke_review_schedule' );

/**
 * Whether a copy was staged through the Elementor route.
 *
 * @param WP_Post $copy Copy.
 * @return bool
 */
function wpbruecke_review_is_elementor_copy( $copy ) {
	return function_exists( 'wpbruecke_elementor_apply_copy' ) && (bool) get_post_meta( $copy->ID, WPBRUECKE_ELEMENTOR_BASE_META, true );
}

/**
 * Copy all GeneratePress `_generate-*` post meta from a staged copy onto the live post (M-G2 / R19).
 *
 * @param int $copy_id   Staged copy post ID.
 * @param int $source_id Live post ID.
 */
function wpbruecke_review_copy_generate_meta( $copy_id, $source_id ) {
	$all_copy_meta = get_post_meta( (int) $copy_id );
	if ( ! is_array( $all_copy_meta ) ) {
		return;
	}
	foreach ( $all_copy_meta as $meta_key => $values ) {
		if ( 0 !== strpos( (string) $meta_key, '_generate-' ) ) {
			continue;
		}
		$val = get_post_meta( (int) $copy_id, $meta_key, true );
		if ( '' === $val || null === $val ) {
			delete_post_meta( (int) $source_id, $meta_key );
		} else {
			update_post_meta( (int) $source_id, $meta_key, wp_slash( $val ) );
		}
	}
}

/**
 * POST apply: copy a draft copy onto its live post with the person's own rights, then trash the copy.
 */
function wpbruecke_review_apply() {
	$copy      = wpbruecke_review_begin( 'apply' );
	$source_id = (int) get_post_meta( $copy->ID, '_wpbruecke_source', true );
	$source    = $source_id && $source_id !== $copy->ID ? get_post( $source_id ) : null;
	if ( ! $source || 'trash' === $source->post_status || $source->post_type !== $copy->post_type ) {
		wpbruecke_review_redirect( $copy->ID, 'no_source' );
	}
	if ( ! current_user_can( 'edit_post', $source->ID ) || ! current_user_can( 'delete_post', $copy->ID ) ) {
		wpbruecke_review_redirect( $copy->ID, 'denied' );
	}
	if ( wpbruecke_review_is_elementor_copy( $copy ) ) {
		$result = wpbruecke_elementor_apply_copy( $copy );
		if ( is_wp_error( $result ) ) {
			$codes = array(
				'rest_forbidden'   => 'denied',
				'live_changed'     => 'live_changed',
				'kses_would_strip' => 'kses_stripped',
			);
			$code  = $result->get_error_code();
			wpbruecke_review_redirect( $copy->ID, isset( $codes[ $code ] ) ? $codes[ $code ] : 'failed' );
		}
		wpbruecke_review_redirect( $source->ID, 'applied' );
	}
	$result = wp_update_post(
		wp_slash(
			array(
				'ID'           => $source->ID,
				'post_title'   => $copy->post_title,
				'post_content' => $copy->post_content,
				'post_excerpt' => $copy->post_excerpt,
			)
		),
		true
	);
	if ( is_wp_error( $result ) || ! $result ) {
		wpbruecke_review_redirect( $copy->ID, 'failed' );
	}
	$thumbnail = (int) get_post_meta( $copy->ID, '_thumbnail_id', true );
	if ( $thumbnail ) {
		set_post_thumbnail( $source->ID, $thumbnail );
	} else {
		delete_post_thumbnail( $source->ID );
	}
	foreach ( wpbruecke_seo_copy_keys() as $key ) {
		if ( metadata_exists( 'post', $copy->ID, $key ) ) {
			update_post_meta( $source->ID, $key, wp_slash( get_post_meta( $copy->ID, $key, true ) ) );
		}
	}
	wpbruecke_review_copy_generate_meta( $copy->ID, $source->ID );
	update_post_meta( $copy->ID, '_wpbruecke_applied', time() );
	wp_trash_post( $copy->ID );
	wpbruecke_review_redirect( $source->ID, 'applied' );
}
add_action( 'admin_post_wpbruecke_review_apply', 'wpbruecke_review_apply' );

/**
 * POST brand (0.5.0 compatibility): apply staged gp_colors/gp_typography lines.
 */
function wpbruecke_review_brand() {
	wpbruecke_review_begin( 'brand' );
	if ( ! current_user_can( 'edit_theme_options' ) ) {
		wpbruecke_review_redirect( 0, 'denied' );
	}
	$result = wpbruecke_apply_staged_brand();
	if ( is_wp_error( $result ) ) {
		$code = 'wpbruecke_not_generatepress' === $result->get_error_code() ? 'not_gp' : 'nothing_staged';
		wpbruecke_review_redirect( 0, $code );
	}
	wpbruecke_review_redirect( 0, 'brand_applied' );
}
add_action( 'admin_post_wpbruecke_review_brand', 'wpbruecke_review_brand' );

/**
 * POST wpbruecke_changeset_apply: apply all or selected staged lines with per-line capability checks.
 */
function wpbruecke_review_changeset_apply() {
	check_admin_referer( wpbruecke_changeset_nonce_action( 'apply' ) );
	if ( ! current_user_can( 'edit_posts' ) ) {
		wpbruecke_review_redirect( 0, 'denied' );
	}
	// phpcs:disable WordPress.Security.NonceVerification.Missing -- verified above via check_admin_referer.
	$mode     = isset( $_POST['mode'] ) ? sanitize_key( wp_unslash( $_POST['mode'] ) ) : 'all';
	$selected = null;
	if ( 'selected' === $mode ) {
		$raw_ops  = isset( $_POST['ops'] ) && is_array( $_POST['ops'] ) ? array_map( 'sanitize_text_field', wp_unslash( $_POST['ops'] ) ) : array();
		$selected = array_values( array_filter( $raw_ops ) );
	}
	// phpcs:enable
	$res = wpbruecke_changeset_apply( $selected );
	if ( is_wp_error( $res ) ) {
		$err_code = $res->get_error_code();
		wpbruecke_review_set_detail( $res->get_error_message() );
		$map = array(
			'wpbruecke_denied'             => 'denied',
			'wpbruecke_nothing_staged'     => 'cs_nothing',
			'wpbruecke_nothing_selected'   => 'cs_nothing',
			'wpbruecke_missing_dependency' => 'cs_dep_missing',
		);
		wpbruecke_review_redirect( 0, isset( $map[ $err_code ] ) ? $map[ $err_code ] : 'failed' );
	}
	$has_skips = ! empty( $res['skipped_denied'] ) || ! empty( $res['skipped_conflict'] ) || ! empty( $res['failed'] );
	if ( $has_skips ) {
		wpbruecke_review_set_detail(
			sprintf(
				'Applied: %d, conflicts: %d, denied: %d, failed: %d.',
				count( $res['applied'] ),
				count( $res['skipped_conflict'] ),
				count( $res['skipped_denied'] ),
				count( $res['failed'] )
			)
		);
		wpbruecke_review_redirect( 0, 'cs_partial' );
	}
	wpbruecke_review_redirect( 0, 'cs_applied' );
}
add_action( 'admin_post_wpbruecke_changeset_apply', 'wpbruecke_review_changeset_apply' );

/**
 * POST wpbruecke_changeset_undo: undo the last applied snapshot with per-line capability & after_hash checks.
 */
function wpbruecke_review_changeset_undo() {
	check_admin_referer( wpbruecke_changeset_nonce_action( 'undo' ) );
	if ( ! current_user_can( 'edit_posts' ) ) {
		wpbruecke_review_redirect( 0, 'denied' );
	}
	$res = wpbruecke_changeset_undo();
	if ( is_wp_error( $res ) ) {
		$err_code = $res->get_error_code();
		wpbruecke_review_set_detail( $res->get_error_message() );
		$code = 'wpbruecke_denied' === $err_code ? 'denied' : ( 'wpbruecke_nothing_to_undo' === $err_code ? 'cs_no_undo' : 'failed' );
		wpbruecke_review_redirect( 0, $code );
	}
	if ( ! empty( $res['skipped_edited'] ) ) {
		$names = array();
		foreach ( $res['skipped_edited'] as $sk ) {
			$names[] = $sk['words'] . ' (' . $sk['reason'] . ')';
		}
		wpbruecke_review_set_detail( implode( '; ', $names ) );
		wpbruecke_review_redirect( 0, 'cs_undone_part' );
	}
	wpbruecke_review_redirect( 0, 'cs_undone' );
}
add_action( 'admin_post_wpbruecke_changeset_undo', 'wpbruecke_review_changeset_undo' );

/**
 * POST wpbruecke_changeset_discard: discard all staged ops.
 */
function wpbruecke_review_changeset_discard() {
	check_admin_referer( wpbruecke_changeset_nonce_action( 'discard' ) );
	if ( ! current_user_can( 'edit_posts' ) ) {
		wpbruecke_review_redirect( 0, 'denied' );
	}
	wpbruecke_changeset_discard( null );
	wpbruecke_review_redirect( 0, 'cs_discarded' );
}
add_action( 'admin_post_wpbruecke_changeset_discard', 'wpbruecke_review_changeset_discard' );

/**
 * Render the blocking go-live warning listing any pending legal skeleton drafts (L2, R44).
 *
 * @param int $skip_post_id Post ID already showing the inline skeleton banner above.
 */
function wpbruecke_review_legal_skeletons_section( $skip_post_id = 0 ) {
	if ( ! function_exists( 'wpbruecke_legal_list_skeletons' ) ) {
		return;
	}
	$items = array();
	foreach ( wpbruecke_legal_list_skeletons() as $row ) {
		if ( (int) $row['id'] !== (int) $skip_post_id ) {
			$items[] = $row;
		}
	}
	if ( empty( $items ) ) {
		return;
	}
	echo '<div class="notice notice-error wpbruecke-legal-skeleton-warning" style="max-width:1040px;margin:16px 0;">';
	echo '<p><strong>' . esc_html__( 'Blocking go-live warning: legal skeleton pages still need your legal text.', 'wpbruecke-connector' ) . '</strong></p>';
	echo '<ul>';
	foreach ( $items as $row ) {
		$pid   = (int) $row['id'];
		$title = '' !== (string) $row['title'] ? (string) $row['title'] : '#' . $pid;
		echo '<li style="margin-bottom:8px;"><a href="' . esc_url( wpbruecke_review_url( $pid ) ) . '">' . esc_html( $title ) . '</a> (' . esc_html( (string) $row['status'] ) . ') ';
		$can_confirm = ( 'page' === $row['type'] ) ? current_user_can( 'edit_page', $pid ) : current_user_can( 'edit_post', $pid );
		if ( $can_confirm ) {
			wpbruecke_review_form_open( 'legal_confirm', $pid );
			submit_button( __( 'My legal text is in', 'wpbruecke-connector' ), 'secondary', 'submit', false );
			echo '</form>';
		}
		echo '</li>';
	}
	echo '</ul></div>';
}

/**
 * POST legal_confirm ("My legal text is in"): removes _wpbruecke_legal_skeleton after nonce & edit_page check.
 */
function wpbruecke_review_legal_confirm() {
	$post = wpbruecke_review_begin( 'legal_confirm' );
	if ( 'page' === $post->post_type && ! current_user_can( 'edit_page', $post->ID ) ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( function_exists( 'wpbruecke_legal_clear_skeleton' ) ) {
		wpbruecke_legal_clear_skeleton( $post->ID );
	} else {
		delete_post_meta( $post->ID, '_wpbruecke_legal_skeleton' );
	}
	wpbruecke_review_redirect( $post->ID, 'legal_confirmed' );
}
add_action( 'admin_post_wpbruecke_review_legal_confirm', 'wpbruecke_review_legal_confirm' );
