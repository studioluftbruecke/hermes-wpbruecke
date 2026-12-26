<?php
/**
 * Stand-ins for the few Elementor classes includes/elementor.php calls (test-elementor.php only).
 * The real behaviour is proven in the harness; these keep the route logic testable without WordPress.
 */

namespace Elementor {
	class Utils {
		public static function kses_post_deep( $data ) {
			if ( is_array( $data ) ) {
				foreach ( $data as $k => $v ) {
					$data[ $k ] = self::kses_post_deep( $v );
				}
				return $data;
			}
			return is_string( $data ) ? wp_kses_post( $data ) : $data;
		}
	}

	class Fake_Document {
		public $id;
		public function __construct( $id ) {
			$this->id = $id;
		}
		public function get_elements_data() {
			$raw = get_post_meta( $this->id, '_elementor_data', true );
			$out = json_decode( (string) $raw, true );
			return is_array( $out ) ? $out : array();
		}
		public function save( $data ) {
			$GLOBALS['saves'][] = array( 'id' => $this->id, 'keys' => array_keys( $data ) );
			if ( ! current_user_can( 'edit_post', $this->id ) ) {
				return false;
			}
			$elements = $data['elements'];
			if ( ! current_user_can( 'unfiltered_html' ) ) {
				$elements = Utils::kses_post_deep( $elements );
			}
			$elements = self::drop_dynamic( $elements, ! empty( $GLOBALS['save_drops_dynamic'] ) );
			if ( ! empty( $GLOBALS['save_strips_title_script'] ) ) {
				// Elementor's own heading sanitising: a script in a title goes, even for unfiltered_html.
				$json     = preg_replace( '#(\"title\":\"[^\"]*?)<script>.*?<\\\\/script>#', '$1', json_encode( $elements ) );
				$elements = json_decode( $json, true );
			}
			$GLOBALS['meta'][ $this->id ]['_elementor_data'] = json_encode( $elements );
			unset( $GLOBALS['meta'][ $this->id ]['_elementor_css'], $GLOBALS['meta'][ $this->id ]['_elementor_element_cache'] );
			if ( ! empty( $GLOBALS['save_throws'] ) ) {
				throw new \TypeError( 'an atomic prop type it cannot read' );
			}
			return true;
		}
		/** Like Controls_Stack::sanitize_settings: a tag the dynamic tags manager cannot resolve becomes []. */
		private static function drop_dynamic( $elements, $all ) {
			$known = function ( $text ) use ( $all ) {
				$data = Plugin::$instance->dynamic_tags->tag_text_to_tag_data( (string) $text );
				return ! $all && $data && Plugin::$instance->dynamic_tags->get_tag_info( $data['name'] );
			};
			foreach ( $elements as $i => $el ) {
				$s = isset( $el['settings'] ) && is_array( $el['settings'] ) ? $el['settings'] : array();
				foreach ( $s as $key => $value ) {
					if ( '__dynamic__' === $key && is_array( $value ) ) {
						$s[ $key ] = array_filter( $value, $known );
					} elseif ( is_array( $value ) ) {
						foreach ( $value as $j => $item ) {
							if ( is_array( $item ) && isset( $item['__dynamic__'] ) && is_array( $item['__dynamic__'] ) ) {
								$s[ $key ][ $j ]['__dynamic__'] = array_filter( $item['__dynamic__'], $known );
							}
						}
					}
				}
				$elements[ $i ]['settings'] = $s;
				if ( ! empty( $el['elements'] ) ) {
					$elements[ $i ]['elements'] = self::drop_dynamic( $el['elements'], $all );
				}
			}
			return $elements;
		}
	}

	class Fake_Dynamic_Tags {
		public $names;
		public function __construct( $names ) {
			$this->names = $names;
		}
		public function tag_text_to_tag_data( $tag_text ) {
			preg_match( '/id="(.*?(?="))"/', $tag_text, $id );
			preg_match( '/name="(.*?(?="))"/', $tag_text, $name );
			preg_match( '/settings="(.*?(?="]))/', $tag_text, $settings );
			if ( ! $id || ! $name || ! $settings ) {
				return null;
			}
			return array( 'id' => $id[1], 'name' => $name[1], 'settings' => json_decode( urldecode( $settings[1] ), true ) );
		}
		public function get_tag_info( $name ) {
			return in_array( $name, $this->names, true ) ? array( 'name' => $name ) : null;
		}
	}

	class Fake_Documents {
		public function get( $id, $from_cache = true ) {
			return new Fake_Document( $id );
		}
	}

	class Fake_Db {
		public function copy_elementor_meta( $from, $to ) {
			if ( ! empty( $GLOBALS['copy_throws'] ) ) {
				$GLOBALS['meta'][ $to ]['_elementor_edit_mode'] = 'builder';
				throw new \Error( 'copy failed part way' );
			}
			foreach ( $GLOBALS['meta'][ $from ] as $key => $value ) {
				if ( 0 === strpos( $key, '_elementor' ) || in_array( $key, array( '_wp_page_template', '_thumbnail_id' ), true ) ) {
					if ( '_elementor_data' === $key && ! current_user_can( 'unfiltered_html' ) ) {
						$value = json_encode( Utils::kses_post_deep( json_decode( $value, true ) ) );
					}
					$GLOBALS['meta'][ $to ][ $key ] = $value;
				}
			}
		}
	}

	class Fake_Types {
		public $known;
		public function __construct( $known ) {
			$this->known = $known;
		}
		public function get_widget_types( $t ) {
			return in_array( $t, $this->known, true ) ? new \stdClass() : null;
		}
		public function get_element_types( $t ) {
			return in_array( $t, $this->known, true ) ? new \stdClass() : null;
		}
	}

	class Plugin {
		public static $instance;
		public $documents;
		public $db;
		public $widgets_manager;
		public $elements_manager;
		public $dynamic_tags;
	}
}

namespace Elementor\Core\Files\CSS {
	class Post {
		public $id;
		public static function create( $id ) {
			$p     = new self();
			$p->id = $id;
			return $p;
		}
		public function delete() {
			unset( $GLOBALS['meta'][ $this->id ]['_elementor_css'] );
			$GLOBALS['css_deleted'][] = $this->id;
		}
	}
}
