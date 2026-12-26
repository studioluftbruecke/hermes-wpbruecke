<?php
/**
 * Stand-ins for WordPress and FluentCRM 3.3.5 that includes/fluentcrm.php calls, for
 * test-fluentcrm.php. FluentCRM's parts copy the behaviour measured on a real site: permissions
 * stored per user in one meta row (attachPermissions replaces the whole list), the filter
 * fluent_crm/user_permissions applied on every read, and a per-request cache in
 * currentUserPermissions() that only currentUserPermissions( false ) refreshes; the abilities check
 * that cache, as MCPHelper::requireAnyCap does.
 */

namespace FluentCrm\App\Services {
	class PermissionManager {
		public static $cache = array();

		public static function getUserPermissions( $user = false ) {
			$user = is_numeric( $user ) ? get_user_by( 'id', $user ) : $user;
			if ( ! $user ) {
				return array();
			}
			$row   = fluentcrm_get_meta( $user->ID, 'FluentCrm\App\Models\User', 'manager_permissions' );
			$perms = $row ? (array) $row->value : array();
			return array_values( apply_filters( 'fluent_crm/user_permissions', $perms, $user ) );
		}

		public static function currentUserPermissions( $cached = true ) {
			$uid = get_current_user_id();
			if ( $cached && isset( self::$cache[ $uid ] ) ) {
				return self::$cache[ $uid ];
			}
			self::$cache[ $uid ] = self::getUserPermissions( $uid );
			return self::$cache[ $uid ];
		}

		public static function currentUserCan( $permission ) {
			return in_array( $permission, self::currentUserPermissions(), true );
		}

		public static function attachPermissions( $user, $permissions ) {
			$GLOBALS['attach_calls'][] = array( $user->ID, array_values( $permissions ) );
			fluentcrm_update_meta( $user->ID, 'FluentCrm\App\Models\User', 'manager_permissions', array_values( $permissions ) );
			return $user;
		}
	}
}

namespace FluentCrm\App\Models {
	class Subscriber {
		public $id;
		public $user_id;
		public $email;
		public $status;
		public $saved = 0;

		public $first_name = '';

		public static function where( $key, $value ) {
			return new SubscriberQuery( $key, $value );
		}

		public static function find( $id ) {
			return ( new SubscriberQuery( 'id', $id ) )->first();
		}

		/** The contact FluentCRM 3.3.5 renders SmartCodes for (EmailTools::buildRenderedEmail, Helper::getSampleContact). */
		public static function render_for( $input, $require_recipient ) {
			$c = empty( $input['against_contact_id'] ) ? null : self::find( $input['against_contact_id'] );
			if ( ! $c && $require_recipient && ! empty( $input['to_email'] ) ) {
				$c = self::where( 'email', $input['to_email'] )->first();
			}
			if ( ! $c ) {
				$c = self::where( 'user_id', get_current_user_id() )->first();
			}
			if ( ! $c && $GLOBALS['contacts'] ) {
				$c = reset( $GLOBALS['contacts'] );   // the oldest contact
			}
			return $c;
		}

		public function save() {
			$this->saved++;
			return true;
		}
	}

	class SubscriberQuery {
		private $key;
		private $value;

		public function __construct( $key, $value ) {
			$this->key   = $key;
			$this->value = $value;
		}

		public function first() {
			foreach ( $GLOBALS['contacts'] as $c ) {
				if ( $c->{$this->key} == $this->value ) { // phpcs:ignore Universal.Operators.StrictComparisons -- ids as int or string
					return $c;
				}
			}
			return null;
		}
	}

	class Campaign {
		public $id;
		public $status;
		public $title;
		public $created_by;

		public static function find( $id ) {
			return isset( $GLOBALS['campaigns'][ (int) $id ] ) ? $GLOBALS['campaigns'][ (int) $id ] : null;
		}
	}
}

namespace {
	define( 'ABSPATH', '/' );
	define( 'FLUENTCRM_PLUGIN_VERSION', '3.3.5' );

	$GLOBALS['opts']         = array();
	$GLOBALS['usermeta']     = array();
	$GLOBALS['fcrm_meta']    = array();
	$GLOBALS['users']        = array();
	$GLOBALS['current']      = 0;
	$GLOBALS['filters']      = array();
	$GLOBALS['routes']       = array();
	$GLOBALS['contacts']     = array();
	$GLOBALS['campaigns']    = array();
	$GLOBALS['ability_runs'] = array();
	$GLOBALS['attach_calls'] = array();
	$GLOBALS['mails']        = array();
	$GLOBALS['contact_seq']  = 100;

	class WP_Error {
		public $code;
		public $message;
		public $data;
		public function __construct( $code = '', $message = '', $data = null ) {
			$this->code    = $code;
			$this->message = $message;
			$this->data    = $data;
		}
		public function get_error_code() {
			return $this->code;
		}
		public function get_error_message() {
			return $this->message;
		}
		public function get_error_data() {
			return $this->data;
		}
	}

	class WP_REST_Response {
		public $data;
		public function __construct( $data = null ) {
			$this->data = $data;
		}
		public function get_data() {
			return $this->data;
		}
	}

	class WP_REST_Request {
		private $json;
		public function __construct( $json ) {
			$this->json = $json;
		}
		public function get_json_params() {
			return $this->json;
		}
	}

	class WP_REST_Server {
		const READABLE  = 'GET';
		const CREATABLE = 'POST';
	}

	class WP_User {
		public $ID;
		public $user_login;
		public $user_email;
		public $display_name;
		public $caps;
		public function __construct( $id, $login, $caps ) {
			$this->ID           = $id;
			$this->user_login   = $login;
			$this->user_email   = $login . '@example.test';
			$this->display_name = ucfirst( $login );
			$this->caps         = $caps;
		}
	}

	class Stub_Ability {
		public $name;
		public function __construct( $name ) {
			$this->name = $name;
		}
		public function execute( $input ) {
			// FluentCRM's permission_callback: MCPHelper::requireAnyCap( ['fcrm_manage_emails'] ).
			if ( ! \FluentCrm\App\Services\PermissionManager::currentUserCan( 'fcrm_manage_emails' ) ) {
				return new WP_Error( 'ability_invalid_permissions', 'Ability does not have necessary permission.', array( 'status' => 403 ) );
			}
			// render-email-preview and send-test-email: a named render contact needs fcrm_read_contacts.
			if ( ( ! empty( $input['against_contact_id'] ) || ! empty( $input['against_contact_email'] ) ) && ! \FluentCrm\App\Services\PermissionManager::currentUserCan( 'fcrm_read_contacts' ) ) {
				return new WP_Error( 'forbidden', 'You do not have permission to perform this action', array( 'status' => 403 ) );
			}
			$GLOBALS['ability_runs'][] = array( $this->name, $input, get_current_user_id(), \FluentCrm\App\Services\PermissionManager::currentUserPermissions() );
			if ( 'fluent-crm/upsert-campaign' === $this->name ) {
				$id = empty( $input['campaign_id'] ) ? 77 : (int) $input['campaign_id'];
				if ( empty( $GLOBALS['campaigns'][ $id ] ) ) {
					$c                         = new \FluentCrm\App\Models\Campaign();
					$c->id                     = $id;
					$c->status                 = 'draft';
					$c->title                  = isset( $input['title'] ) ? $input['title'] : 'x';
					$c->created_by             = get_current_user_id();
					$GLOBALS['campaigns'][ $id ] = $c;
				}
				return array( 'ok' => true, 'campaign' => array( 'id' => $id, 'title' => $GLOBALS['campaigns'][ $id ]->title ) );
			}
			$test = 'fluent-crm/send-test-email' === $this->name;
			$c    = \FluentCrm\App\Models\Subscriber::render_for( $input, $test );
			$who  = \FluentCrm\App\Services\PermissionManager::currentUserCan( 'fcrm_read_contacts' ) ? array( 'contact_id' => (int) $c->id, 'email' => $c->email ) : array( 'note' => 'Identity hidden' );
			$text = 'Hello ' . $c->first_name . ',';
			if ( $test ) {
				$GLOBALS['mails'][] = array( 'to' => $input['to_email'], 'name' => $c->first_name, 'body' => $text );
				return array( 'ok' => true, 'sent' => true, 'to' => $input['to_email'], 'rendered_against' => $who );
			}
			return array( 'ok' => true, 'text' => $text, 'html' => '<p>' . $text . '</p>', 'rendered_against' => $who );
		}
	}

	/** $wpdb for the raw deactivation (FluentCRM not loaded): prepare() as WordPress 6.2+ does, %i included. */
	class Stub_WPDB {
		public $prefix  = 'wp_';
		public $queries = array();
		public $rows    = array();
		public function prepare( $query, ...$args ) {
			$i = 0;
			return preg_replace_callback(
				'/%([isd])/',
				function ( $m ) use ( &$i, $args ) {
					$v = $args[ $i++ ];
					return 'i' === $m[1] ? '`' . str_replace( '`', '``', $v ) . '`' : ( 'd' === $m[1] ? (string) (int) $v : "'" . addslashes( $v ) . "'" );
				},
				$query
			);
		}
		public function get_var( $q ) {
			$this->queries[] = $q;
			return 'wp_fc_meta';
		}
		public function get_row( $q ) {
			$this->queries[] = $q;
			return isset( $this->rows[ $q ] ) ? $this->rows[ $q ] : null;
		}
		public function update( $table, $data, $where ) {
			$this->queries[] = array( $table, $data, $where );
			return 1;
		}
	}
	$GLOBALS['wpdb'] = new Stub_WPDB();
	function is_serialized( $v ) {
		return is_string( $v ) && 1 === preg_match( '/^a:\d+:/', $v );
	}
	function maybe_serialize( $v ) {
		return is_array( $v ) ? serialize( $v ) : $v;
	}

	function add_action( $h, $f, $p = 10, $n = 1 ) {}
	function add_filter( $h, $f, $p = 10, $n = 1 ) {
		$GLOBALS['filters'][ $h ][] = $f;
	}
	function remove_filter( $h, $f, $p = 10 ) {
		foreach ( isset( $GLOBALS['filters'][ $h ] ) ? $GLOBALS['filters'][ $h ] : array() as $i => $g ) {
			if ( $g === $f ) {
				unset( $GLOBALS['filters'][ $h ][ $i ] );
			}
		}
	}
	function apply_filters( $h, $v, ...$args ) {
		foreach ( isset( $GLOBALS['filters'][ $h ] ) ? $GLOBALS['filters'][ $h ] : array() as $f ) {
			$v = $f( $v, ...$args );
		}
		return $v;
	}
	function __( $t, $d = '' ) {
		return $t;
	}
	function admin_url( $p = '' ) {
		return 'https://site.test/wp-admin/' . $p;
	}
	function get_option( $k, $d = false ) {
		return array_key_exists( $k, $GLOBALS['opts'] ) ? $GLOBALS['opts'][ $k ] : $d;
	}
	function update_option( $k, $v, $a = null ) {
		$GLOBALS['opts'][ $k ] = $v;
		return true;
	}
	function delete_option( $k ) {
		unset( $GLOBALS['opts'][ $k ] );
		return true;
	}
	function get_user_by( $field, $v ) {
		return isset( $GLOBALS['users'][ (int) $v ] ) ? $GLOBALS['users'][ (int) $v ] : false;
	}
	function user_can( $user, $cap ) {
		return ! empty( $user->caps[ $cap ] );
	}
	function get_current_user_id() {
		return $GLOBALS['current'];
	}
	function wp_get_current_user() {
		return isset( $GLOBALS['users'][ $GLOBALS['current'] ] ) ? $GLOBALS['users'][ $GLOBALS['current'] ] : new WP_User( 0, '', array() );
	}
	function is_user_logged_in() {
		return $GLOBALS['current'] > 0;
	}
	function current_user_can( $cap ) {
		return isset( $GLOBALS['users'][ $GLOBALS['current'] ] ) && user_can( $GLOBALS['users'][ $GLOBALS['current'] ], $cap );
	}
	function update_user_meta( $u, $k, $v ) {
		$GLOBALS['usermeta'][ $u ][ $k ] = $v;
	}
	function delete_user_meta( $u, $k ) {
		unset( $GLOBALS['usermeta'][ $u ][ $k ] );
	}
	function is_email( $e ) {
		return is_string( $e ) && (bool) preg_match( '/^[^@\s]+@[^@\s]+\.[a-z]+$/', $e );
	}
	function sanitize_email( $e ) {
		return trim( (string) $e );
	}
	function fluentcrm_get_meta( $id, $type, $key ) {
		return isset( $GLOBALS['fcrm_meta'][ $id ] ) ? (object) array( 'value' => $GLOBALS['fcrm_meta'][ $id ] ) : null;
	}
	function fluentcrm_update_meta( $id, $type, $key, $value ) {
		$GLOBALS['fcrm_meta'][ $id ] = $value;
	}
	function FluentCrmApi( $what ) { // phpcs:ignore WordPress.NamingConventions.ValidFunctionName -- FluentCRM's name
		return new class() {
			public function createOrUpdate( $data ) {
				if ( ! is_email( $data['email'] ) ) {
					return false;   // FluentCRM refuses a contact without a valid address
				}
				$c             = new \FluentCrm\App\Models\Subscriber();
				$c->id         = ++$GLOBALS['contact_seq'];
				$c->email      = $data['email'];
				$c->first_name = isset( $data['first_name'] ) ? $data['first_name'] : '';
				$c->status     = $data['status'];
				$c->user_id    = null;
				$GLOBALS['contacts'][] = $c;
				return $c;
			}
		};
	}
	function wp_get_ability( $name ) {
		return in_array( $name, array( 'fluent-crm/upsert-campaign', 'fluent-crm/render-email-preview', 'fluent-crm/send-test-email' ), true ) ? new Stub_Ability( $name ) : null;
	}
	function rest_ensure_response( $v ) {
		return $v instanceof WP_REST_Response ? $v : new WP_REST_Response( $v );
	}
	function is_wp_error( $v ) {
		return $v instanceof WP_Error;
	}
	function register_rest_route( $ns, $route, $args ) {
		$GLOBALS['routes'][ $route ] = $args;
	}
	function time_stub() {
		return 1;
	}
}
