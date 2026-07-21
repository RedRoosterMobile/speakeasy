# frozen_string_literal: true

require "json"
require "net/http"
require "securerandom"
require "uri"

module Tts
  class Generation
    MAX_TEXT_LENGTH = 5_000
    Cancelled = Class.new(StandardError)

    @mutex = Mutex.new
    @active = nil

    class << self
      def start(request_id:, text:)
        job = new(request_id, text)
        @mutex.synchronize do
          raise "Another generation is already running" if @active

          @active = job
        end
        Thread.new do
          Rails.application.executor.wrap { job.run }
        ensure
          @mutex.synchronize { @active = nil if @active.equal?(job) }
        end
      end

      def cancel(request_id)
        @mutex.synchronize { @active&.cancel! if @active&.request_id == request_id }
      end
    end

    attr_reader :request_id

    def initialize(request_id, text)
      @request_id = request_id
      @text = text
      @cancelled = false
    end

    def cancel!
      @cancelled = true
      Net::HTTP.post(cancel_endpoint, "")
      @http&.finish if @http&.started?
    rescue IOError
      nil
    end

    def run
      @started_at = Process.clock_gettime(Process::CLOCK_MONOTONIC)
      stream { |event| broadcast(event) unless @cancelled }
    rescue Cancelled
      broadcast(type: "cancelled")
    rescue StandardError => e
      if @cancelled
        broadcast(type: "cancelled")
      else
        Rails.logger.error("TTS #{@request_id}: #{e.message}")
        broadcast(type: "error", message: e.message)
      end
    end

    private

    def stream
      http = Net::HTTP.new(endpoint.host, endpoint.port)
      @http = http
      request = Net::HTTP::Post.new(endpoint.request_uri, "Content-Type" => "application/json")
      request.body = { text: @text }.to_json
      http.request(request) do |response|
        raise "TTS worker returned #{response.code}" unless response.is_a?(Net::HTTPSuccess)

        buffer = +""
        response.read_body do |chunk|
          buffer << chunk
          while (newline = buffer.index("\n"))
            json = buffer.slice!(0..newline)
            raise Cancelled if @cancelled

            yield JSON.parse(json, symbolize_names: true)
          end
        end
      end
    ensure
      @http = nil
    end

    def endpoint
      URI.join(worker_url, "synthesize")
    end

    def cancel_endpoint
      URI.join(worker_url, "cancel")
    end

    def worker_url
      ENV.fetch("TTS_WORKER_URL", "http://127.0.0.1:5056/").then { |url| url.end_with?("/") ? url : "#{url}/" }
    end

    def broadcast(payload)
      elapsed = (Process.clock_gettime(Process::CLOCK_MONOTONIC) - @started_at).round(3)
      first_pcm = payload[:type] == "pcm" && !@first_pcm
      @first_pcm = true if first_pcm
      if first_pcm
        Rails.logger.info("TTS #{@request_id} first worker chunk at #{elapsed}s")
      elsif %w[complete error].include?(payload[:type])
        Rails.logger.info("TTS #{@request_id} #{payload[:type]} at #{elapsed}s")
      end
      ActionCable.server.broadcast("tts:#{@request_id}", payload.merge(request_id: @request_id))
      Rails.logger.info("TTS #{@request_id} first cable chunk at #{elapsed}s") if first_pcm
    end
  end
end
