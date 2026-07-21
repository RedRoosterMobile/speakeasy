# frozen_string_literal: true

class TtsChannel < ApplicationCable::Channel
  REQUEST_ID = /\A[\w-]{8,64}\z/

  def subscribed
    @request_id = params[:request_id].to_s
    reject unless @request_id.match?(REQUEST_ID)

    stream_from "tts:#{@request_id}"
  end

  def generate(data)
    text = data["text"].to_s
    return transmit({ type: "error", request_id: @request_id, message: "Enter valid UTF-8 text up to #{Tts::Generation::MAX_TEXT_LENGTH} characters" }) unless text.valid_encoding?

    text = text.strip
    return transmit({ type: "error", request_id: @request_id, message: "Enter up to #{Tts::Generation::MAX_TEXT_LENGTH} characters" }) if text.empty? || text.length > Tts::Generation::MAX_TEXT_LENGTH

    Tts::Generation.start(request_id: @request_id, text: text)
    Rails.logger.info("TTS #{@request_id} accepted")
    transmit({ type: "accepted", request_id: @request_id })
  rescue RuntimeError => e
    transmit({ type: "error", request_id: @request_id, message: e.message })
  end

  def stop
    Tts::Generation.cancel(@request_id)
    transmit({ type: "cancelled", request_id: @request_id })
  end

  def unsubscribed
    Tts::Generation.cancel(@request_id)
  end
end
