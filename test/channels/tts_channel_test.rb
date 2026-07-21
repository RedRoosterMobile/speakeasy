# frozen_string_literal: true

require "test_helper"

class TtsChannelTest < ActionCable::Channel::TestCase
  test "rejects an invalid request id" do
    subscribe request_id: "no"

    assert subscription.rejected?
  end

  test "rejects blank text without starting the worker" do
    subscribe request_id: "valid-request-id"

    perform :generate, text: "   "

    assert_equal({ "type" => "error", "request_id" => "valid-request-id", "message" => "Enter up to 5000 characters" }, transmissions.last)
  end

  test "rejects invalid UTF-8 text" do
    subscribe request_id: "valid-request-id"

    perform :generate, text: "\xFF".dup.force_encoding("UTF-8")

    assert_equal "Enter valid UTF-8 text up to 5000 characters", transmissions.last["message"]
  end

  test "Stop immediately tells the browser to stop" do
    subscribe request_id: "valid-request-id"

    perform :stop

    assert_equal({ "type" => "cancelled", "request_id" => "valid-request-id" }, transmissions.last)
  end
end
